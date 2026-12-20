'use strict';

// Stage and export consume the same resolved style. No network other than
// StreamCut's loopback API, and no style data is added to analysis requests.
const EditingStyles = (() => {
  let library, loading;
  async function load() {
    if (!loading) loading = api('/api/editing-styles').then(data => library = data)
      .catch(error => { loading = null; throw error; });
    return loading;
  }
  const classic = 'classic';
  function description(key) {
    if (key === classic) return 'V3 · Context colours';
    const [mode, font, colour] = key.split('.');
    const name = library.fonts.find(f => f.id === font)?.label || font;
    return colour[0].toUpperCase() + colour.slice(1) + ' ' + name + ' · ' + library.modes[mode];
  }
  function automatic(plan) {
    const {ratings, defaults} = library.prefs;
    const choice = defaults[plan.branch] || plan.suggested || classic;
    return ratings[choice] === 'hide' ? classic : choice;
  }
  function button(text) {
    const el = node('button', 'secondary', text);
    el.type = 'button';
    return el;
  }
  function options(select, rows) {
    select.replaceChildren(...rows.map(([id, name]) => new Option(name, id)));
  }
  // Write only style settings chosen here. No transcript, clip or review text.
  function exportNote() {
    const lines = ['# StreamCut editing preferences', '', '## Category defaults', ''];
    const {defaults, ratings} = library.prefs;
    for (const [branch,key] of Object.entries(defaults)) lines.push('- '+branch+' — '+description(key));
    if (!Object.keys(defaults).length) lines.push('Automatic selection for all categories.');
    for (const [rating, title] of [['like','Favourites'], ['hide','Hidden styles']]) {
      lines.push('', '## '+title, '');
      const matches = Object.keys(ratings).filter(k => ratings[k]===rating);
      lines.push(...(matches.length ? matches.map(k => '- '+description(k)) : ['None recorded.']));
    }
    const anchor = document.createElement('a');
    anchor.href = URL.createObjectURL(new Blob([lines.join('\n')+'\n'], {type:'text/markdown;charset=utf-8'}));
    anchor.download = 'StreamCut Editing Preferences.md';
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(anchor.href), 2000);
  }
  function controls({clip, saved, style, track, label, changed}) {
    const plan = clip.edit_plan || {branch:'General',suggested:classic,reason:''};
    const root = node('section','editing-styles');
    const hint = node('p','field-hint');
    const select = node('select');
    select.setAttribute('aria-label','Editing style');
    const custom = node('details','look-details');
    const grid = node('div','look-grid');
    const mode = node('select'), face = node('select'), colour = node('select');
    const styleGuide = node('p','field-hint',plan.reason);
    const like = button('Favourite'), hide = button('Hide'), use = button('Set category default');
    const reset = button('Reset default'), note = button('Save Obsidian note');
    const actions = node('div','actions'), savedHint = node('p','field-hint');
    const badge = node('div','look-heading');
    badge.append(node('span','',plan.branch),node('small','','Local · 0 AI tokens'));
    const live = node('div','look-sample','Wait, what happened?');
    const status = node('p','field-hint');
    status.setAttribute('role','status');
    root.append(badge,label('Editing style',select),hint,custom);
    grid.append(label('Pacing',mode),label('Typeface',face),label('Colour',colour));
    actions.append(like,hide,use,reset,note);
    custom.append(node('summary','','Customise & save styles'),live,grid,styleGuide,actions,savedHint,status);
    // Open cards keep the view the user has seen until they deliberately change it.
    const suggested = automatic(plan);
    let current = saved ? saved.look || classic : suggested;
    let viaAuto = !saved, built = false;
    function rebuild() {
      const entries = [['auto','Auto · '+description(suggested)]];
      const choices = new Set([classic,library.white,library.gold,...Object.keys(library.prefs.ratings)
        .filter(key => library.prefs.ratings[key] === 'like'),current]);
      for (const key of choices) {
        if (key!==current && library.prefs.ratings[key]==='hide') continue;
        entries.push([key,description(key)]);
      }
      entries.push(['custom','Custom…']);
      options(select,entries);
      select.value = viaAuto ? 'auto' : current;
    }
    function fill() {
      if (built) return;
      options(mode,Object.entries(library.modes));
      options(face,library.fonts.map(f => [f.id, f.label+(f.available?'':' (fallback)')]));
      options(colour,Object.keys(library.colours).map(x => [x,x[0].toUpperCase()+x.slice(1)]));
      built = true;
    }
    function sync() {
      const off = track.value==='off';
      root.hidden = style.value!=='v3';
      select.disabled = off;
      custom.hidden = off;
      const [p,f,c] = (current===classic ? library.white : current).split('.');
      const font = library.fonts.find(x => x.id===f);
      const missing = current!==classic && !font.available;
      const suffix = missing ? ' '+font.label+' is unavailable. Using a local fallback.' : '';
      hint.textContent = off ? (clip.subtitle_tracks?.length ?
        'Choose a spoken subtitle track in Advanced settings to style speech.' :
        'No timed speech track. Your headline and video stay available.') :
        (current===classic ? 'Bold capitals · contextual colours' :
          library.modes[p]+' · '+(p==='clean'?'up to four words per phrase':'short phrases'))+suffix;
      if (custom.open) {
        fill();
        mode.value = p; face.value = f; colour.value = c;
        live.style.fontFamily = current===classic ? 'Impact, sans-serif' : '"'+font.label+'", Arial, sans-serif';
        live.style.color = current===classic ? '#FFDF00' : '#'+library.colours[c];
        live.style.textTransform = current===classic || p==='punch' ? 'uppercase' : 'none';
        const rating = library.prefs.ratings[current];
        const fixed = library.prefs.defaults[plan.branch];
        like.disabled = hide.disabled = current===classic;
        like.textContent = rating==='like' ? 'Remove favourite' : 'Favourite';
        hide.textContent = rating==='hide' ? 'Unhide' : 'Hide';
        use.disabled = rating==='hide' || fixed===current;
        reset.hidden = !fixed;
        savedHint.textContent = library.warning || ('Future '+plan.branch.toLowerCase()+' clips use '+
          (fixed ? description(fixed) : 'Auto')+'. Saved clips keep their edits.');
      }
    }
    function choose(key, auto=false) {
      viaAuto=auto;
      current=key;
      status.textContent='';
      rebuild(); sync(); changed();
    }
    select.onchange = () => {
      if (select.value==='custom') {
        custom.open=true;
        if (current===classic) choose(library.white);
        else {rebuild();sync();}
      } else choose(select.value==='auto'?suggested:select.value,select.value==='auto');
    };
    custom.ontoggle=sync;
    for (const el of [mode,face,colour]) el.onchange=()=>choose([mode.value,face.value,colour.value].join('.'));
    let writing=false;
    async function remember(action) {
      if (writing) return;
      writing=true;
      try {
        const prefs = await api('/api/editing-styles',{action,look:current,branch:plan.branch,revision:library.prefs.revision});
        library.prefs=prefs;
        status.textContent='Saved locally. Current edits stay as shown.';
        rebuild(); sync();
      } catch (e) {status.textContent=e.message;}
      finally {writing=false;}
    }
    like.onclick=()=>remember(library.prefs.ratings[current]==='like'?'clear':'like');
    hide.onclick=()=>remember(library.prefs.ratings[current]==='hide'?'clear':'hide');
    use.onclick=()=>remember('use');
    reset.onclick=()=>remember('reset');
    note.onclick=exportNote;
    rebuild(); sync();
    return {root, sync, value:()=>track.value==='off'?classic:current};
  }

  // Compare a single frame using the real export subtitle engine, only on demand.
  function frameCheck(panel, capture, stateKey) {
    const root=node('div','look-check'), buttonCheck=button('Check export frame');
    const hint=node('p','field-hint','Uses a retained frame and nearby speech. No HD download.');
    const frame=node('img','look-frame'), close=button('Close frame');
    frame.alt='Export layout rendered from local footage';
    frame.hidden=close.hidden=true;
    root.append(buttonCheck,close,hint,frame);
    panel.append(root);
    let shownKey;
    function clear() {
      frame.removeAttribute('src');
      frame.hidden=close.hidden=true;
      hint.textContent='Uses a retained frame and nearby speech. No HD download.';
      shownKey=null;
    }
    close.onclick=clear;
    buttonCheck.onclick=async()=>{
      if (buttonCheck.disabled) return;
      const key=stateKey();
      buttonCheck.disabled=true;
      hint.textContent='Rendering one frame locally…';
      try {
        const r=await capture();
        if (key!==stateKey()) {clear();return;}
        frame.src=r.image;
        shownKey=key;
        frame.hidden=close.hidden=false;
        hint.textContent='At '+(r.elapsed_ms/1000).toFixed(2)+' s · '+(r.has_cue?r.font:'No speech')+
          ' · 1080 × 1920 layout from preview footage';
      } catch (e) {clear();hint.textContent=e.message;}
      finally {buttonCheck.disabled=false;}
    };
    return hidden=>{root.hidden=hidden;if(shownKey&&shownKey!==stateKey())clear();};
  }
  return {load,controls,frameCheck};
})();
