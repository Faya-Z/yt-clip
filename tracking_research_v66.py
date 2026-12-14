"""Offline experimental optical-flow tracker. Not wired into production.
Evaluate original feature survival, forward/backward checks and affine consistency.
No feature re-seeding or identity inference after a cut. Low confidence => fit.
"""
from pathlib import Path
import json, math, subprocess

def trial(path,x,y):
    import cv2,numpy as np
    cv2.setNumThreads(2)
    W,H=480,270
    raw=subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-i',str(Path(path).resolve()),'-an','-vf',f'fps=5,scale={W}:{H},format=gray','-frames:v','451','-f','rawvideo','-'],capture_output=True,check=True,timeout=180).stdout
    frames=np.frombuffer(raw,dtype=np.uint8).reshape(-1,H,W);f0=frames[0];center=np.array([x/100*(W-1),y/100*(H-1)],dtype=np.float32);mask=np.zeros_like(f0);cx,cy=np.round(center).astype(int);r=27;mask[max(0,cy-r):min(H,cy+r),max(0,cx-r):min(W,cx+r)]=255
    corners=cv2.goodFeaturesToTrack(f0,80,.012,3,mask=mask,blockSize=5)
    def result(n,why,points=0):return dict(status='fit_fallback',tracked_samples=n,total_samples=len(frames),reason=why,remaining_features=points)
    if corners is None or len(corners)<10:return result(0,'Insufficient textured points')
    initial=corners.reshape(-1,2);previous=initial.copy();orig=initial.copy();last=f0;positions=[center.tolist()]
    for i,frame in enumerate(frames[1:],1):
        new,ok,_=cv2.calcOpticalFlowPyrLK(last,frame,previous.reshape(-1,1,2),None,winSize=(21,21),maxLevel=3)
        if new is None:return result(i,'No optical flow')
        back,bok,_=cv2.calcOpticalFlowPyrLK(frame,last,new,None,winSize=(21,21),maxLevel=3)
        if back is None:return result(i,'No reverse flow')
        q=new.reshape(-1,2);good=ok.ravel().astype(bool)&bok.ravel().astype(bool)&(np.linalg.norm(back.reshape(-1,2)-previous,axis=1)<1.5)&np.isfinite(q).all(axis=1)&(q[:,0]>=0)&(q[:,0]<W)&(q[:,1]>=0)&(q[:,1]<H)
        if good.sum()<10:return result(i,'Insufficient forward/backward feature matches',int(good.sum()))
        q=q[good];orig=orig[good];mat,inliers=cv2.estimateAffinePartial2D(orig,q,method=cv2.RANSAC,ransacReprojThreshold=2.5,maxIters=1000,confidence=.995)
        if mat is None or inliers is None:return result(i,'No stable affine transform')
        keep=inliers.ravel().astype(bool);scale=math.hypot(mat[0,0],mat[0,1]);c=mat[:,:2]@center+mat[:,2]
        if keep.sum()<10 or keep.mean()<.65 or not .45<=scale<=2.4 or not 0<=c[0]<W or not 0<=c[1]<H:return result(i,'Unstable scale or feature consensus',int(keep.sum()))
        # Check the initial local appearance in original coordinates, not just successful flow.
        aligned=cv2.warpAffine(frame,mat,(W,H),flags=cv2.INTER_LINEAR|cv2.WARP_INVERSE_MAP);a=f0[mask>0].astype(float);b=aligned[mask>0].astype(float);corr=float(np.corrcoef(a,b)[0,1])
        if not math.isfinite(corr) or corr<.45:return result(i,'Initial appearance no longer matches',int(keep.sum()))
        previous=q[keep];orig=orig[keep];last=frame;positions.append(c.tolist())
    return dict(status='candidate_tracked',tracked_samples=len(positions),total_samples=len(frames),remaining_features=len(previous),note='Feature consistency only; not proof of subject identity.')

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('directory',type=Path);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    seeds={'c001':(80,44),'c002':(53,60),'c003':(57,46),'c005':(29,64),'c006':(74,42)}
    results={}
    for cid,(x,y) in seeds.items():results[cid]=dict(seed=[x,y],**trial(a.directory/(cid+'.mp4'),x,y))
    a.output.write_text(json.dumps(results,indent=2),encoding='utf8');print(json.dumps(results,indent=2))
