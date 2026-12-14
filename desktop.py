"""Small local Windows desktop front end for the V6.1 job runner.
All network/inference work occurs in the explicit user-started subprocess.
"""
from __future__ import annotations
import os,queue,subprocess,sys,tempfile,threading,webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
import job_runner as runner
ROOT=Path(__file__).resolve().parent

def command(source,requests,total,seconds,model,pause_file):
    if not source.strip():raise ValueError('Paste a replay URL or select a combined replay ZIP.')
    if not all((runner.valid_int(requests,1,100),runner.valid_int(total,1,500),runner.valid_int(seconds,60,3600))):raise ValueError('Check limits: per run 1–100; per job 1–500; footage 60–3600 seconds.')
    args=[sys.executable,'-u',str(ROOT/'job_runner.py'),source,'--run-requests',str(requests),'--job-requests',str(total),'--max-seconds',str(seconds),'--pause-file',str(pause_file)]
    if model.strip():args+=['--model',model.strip()]
    return args

class App:
    def __init__(self,root):
        self.root=root;root.title('StreamCut V6.1 · cloud preview');root.geometry('900x690');root.minsize(740,570)
        self.events=queue.Queue();self.proc=None;self.running=False;self.temp=None;self.job=None
        self.url=tk.StringVar();self.requests=tk.StringVar(value='12');self.total=tk.StringVar(value='100');self.seconds=tk.StringVar(value='540');self.model=tk.StringVar();self.consent=tk.BooleanVar();self.status=tk.StringVar(value='Ready · GPT-6.3 Astra')
        shell=ttk.Frame(root,padding=18);shell.pack(fill='both',expand=True);shell.columnconfigure(0,weight=1);shell.rowconfigure(8,weight=1)
        ttk.Label(shell,text='StreamCut',font=('Segoe UI',24,'bold')).grid(row=0,column=0,sticky='w');ttk.Label(shell,text='Cloud-assisted clip proposals · GPT-6.3 Astra by default · no local LLM').grid(row=1,column=0,sticky='w',pady=(0,15))
        ttk.Label(shell,text='YouTube replay URL or previously collected replay ZIP').grid(row=2,column=0,sticky='w')
        line=ttk.Frame(shell);line.grid(row=3,column=0,sticky='ew',pady=5);line.columnconfigure(0,weight=1);ttk.Entry(line,textvariable=self.url).grid(row=0,column=0,sticky='ew');ttk.Button(line,text='Browse ZIP',command=self.browse).grid(row=0,column=1,padx=(8,0))
        options=ttk.Frame(shell);options.grid(row=4,column=0,sticky='ew',pady=(8,5))
        for i,(label,var) in enumerate([('Requests / run',self.requests),('Requests / job',self.total),('Footage seconds / job',self.seconds)]):
            ttk.Label(options,text=label).grid(row=0,column=i,sticky='w',padx=(0,14));ttk.Entry(options,textvariable=var,width=17).grid(row=1,column=i,sticky='w',padx=(0,14))
        ttk.Label(options,text='Model slug override (optional)').grid(row=0,column=3,sticky='w');ttk.Entry(options,textvariable=self.model,width=23).grid(row=1,column=3,sticky='w')
        ttk.Label(shell,text='Limits count attempted requests, not ChatGPT credits. Keep purchased-credit usage disabled.').grid(row=5,column=0,sticky='w',pady=(4,0))
        ttk.Checkbutton(shell,text='I have permission to analyze this media and agree to send text/still images using my ChatGPT plan.',variable=self.consent).grid(row=6,column=0,sticky='w',pady=7)
        controls=ttk.Frame(shell);controls.grid(row=7,column=0,sticky='ew',pady=7)
        self.start=ttk.Button(controls,text='Continue with ChatGPT · Start / resume',command=self.launch);self.start.pack(side='left');self.pause=ttk.Button(controls,text='Pause after current step',command=self.stop,state='disabled');self.pause.pack(side='left',padx=8)
        ttk.Button(controls,text='Open review',command=self.open_review).pack(side='left');ttk.Button(controls,text='Usage settings',command=lambda:webbrowser.open(runner.cloud.USAGE)).pack(side='right')
        logframe=ttk.Frame(shell);logframe.grid(row=8,column=0,sticky='nsew');logframe.rowconfigure(0,weight=1);logframe.columnconfigure(0,weight=1);self.log=tk.Text(logframe,wrap='word',font=('Consolas',10),background='#161a22',foreground='#ebedf3',insertbackground='white',state='disabled');self.log.grid(row=0,column=0,sticky='nsew');scroll=ttk.Scrollbar(logframe,command=self.log.yview);scroll.grid(row=0,column=1,sticky='ns');self.log.configure(yscrollcommand=scroll.set)
        ttk.Label(shell,textvariable=self.status).grid(row=9,column=0,sticky='w',pady=(8,0));root.protocol('WM_DELETE_WINDOW',self.close);root.after(100,self.poll)
    def browse(self):
        if self.running:return
        f=filedialog.askopenfilename(filetypes=[('Replay ZIP','*.zip')]);
        if f:self.url.set(f)
    def append(self,line):
        self.log.configure(state='normal');self.log.insert('end',line);self.log.see('end');self.log.configure(state='disabled')
    def launch(self):
        if self.running:return
        if not self.consent.get():messagebox.showwarning('Consent','Confirm that you are authorized and agree to use your ChatGPT plan.');return
        try:
            self.temp=tempfile.TemporaryDirectory(prefix='streamcut-ui-');self.pausefile=Path(self.temp.name)/'pause';args=command(self.url.get().strip().strip('"'),int(self.requests.get()),int(self.total.get()),int(self.seconds.get()),self.model.get(),self.pausefile)
        except ValueError as exc:
            if self.temp:self.temp.cleanup();self.temp=None
            messagebox.showerror('Check settings',str(exc));return
        self.running=True;self.job=None;self.start.configure(state='disabled');self.pause.configure(state='normal');self.status.set('Running · sign-in opens in your browser when evidence is ready');self.append('\n--- New run ---\n')
        threading.Thread(target=self.worker,args=(args,),daemon=True).start()
    def worker(self,args):
        try:
            # The UI checkbox is explicit authorization; the runner's stdin receives YES only.
            self.proc=subprocess.Popen(args,cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',env=dict(os.environ,PYTHONUTF8='1',PYTHONUNBUFFERED='1'),creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            self.proc.stdin.write('YES\n');self.proc.stdin.close()
            for line in self.proc.stdout:self.events.put(('log',line))
            code=self.proc.wait();self.events.put(('done',code))
        except Exception as exc:self.events.put(('log','Launcher error: '+type(exc).__name__+'\n'));self.events.put(('done',-1))
    def poll(self):
        try:
            for _ in range(150):
                kind,value=self.events.get_nowait()
                if kind=='log':
                    self.append(value)
                    if value.startswith('Job: '):
                        candidate=Path(value[5:].strip()).resolve()
                        if candidate.is_relative_to((ROOT/'Jobs').resolve()):self.job=candidate
                else:
                    self.running=False;self.proc=None;self.start.configure(state='normal');self.pause.configure(state='disabled');self.status.set('Run ended · review available results or resume' if value==0 else 'Run paused or stopped · see log; resume explicitly')
                    if self.temp:self.temp.cleanup();self.temp=None
        except queue.Empty:pass
        self.root.after(100,self.poll)
    def stop(self):
        if self.running:self.pausefile.touch();self.status.set('Pause requested · current collection/request may finish first');self.pause.configure(state='disabled')
    def open_review(self):
        if self.job and (self.job/'Review.html').is_file():webbrowser.open((self.job/'Review.html').as_uri());return
        file=filedialog.askopenfilename(initialdir=ROOT/'Jobs',filetypes=[('StreamCut review','Review.html')])
        if file:webbrowser.open(Path(file).resolve().as_uri())
    def close(self):
        if self.running:
            self.stop();messagebox.showinfo('Pausing','The current step must finish before closing. This preserves the current job and prevents orphaned collectors.');return
        self.root.destroy()

if __name__=='__main__':
    root=tk.Tk();App(root);root.mainloop()
