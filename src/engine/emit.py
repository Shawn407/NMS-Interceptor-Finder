"""Identify exposed engine emitters in the rear view. All geometry is flight-pose."""
import numpy as np
import appearance as a
from shapes import model3d as m

def exposed(points,faces):
    lo=points.min(0)
    hi=points.max(0)
    keep=(faces[:,:,0].max(1)>=lo[0])&(faces[:,:,0].min(1)<=hi[0])&(faces[:,:,1].max(1)>=lo[1])&(faces[:,:,1].min(1)<=hi[1])&(faces[:,:,2].min(1)<hi[2])
    tri=faces[keep].astype(float)
    if not len(tri):return True
    x,y,z=tri[:,0].T
    u,v,w=(tri[:,1]-tri[:,0]).T
    s,t,r=(tri[:,2]-tri[:,0]).T
    d=u*t-v*s
    for px,py,pz in points:
        with np.errstate(invalid='ignore',divide='ignore'):
            a=((px-x)*t-(py-y)*s)/d
            b=((py-y)*u-(px-x)*v)/d
            if not np.any((a>=0)&(b>=0)&(a+b<=1)&(z+a*w+b*r < pz-1e-4)):
                return True
    return False

def flight(meshes,log=False):
    solid=[o['positions'][o['indices'].reshape(-1,3)] for o in meshes if o['kind'] not in m.MAT_SKIP and o['kind'] not in m.MAT_GLOW and o['kind'] not in m.MAT_GLASS]
    faces=np.concatenate(solid)
    result={}
    for o in meshes:
        if o['kind']!=m.MAT_JET or 'Stage1' not in o['path']: continue
        for points in a.components(o['positions'],o['indices']):
            visible=exposed(points,faces)
            if log: print(o['owner'],points.mean(0).round(2),visible)
            if visible:
                result[a._emitter_id(points)]=((points.min(0)+points.max(0))*.5).tolist()
    return result
