"""Compile generated mathematics to plain arrays in a fresh, hostless QuickJS context."""

import json
from pathlib import Path
import sys

# No host callbacks or module loader. Functions collect descriptions, never Blender operations.
GEOMETRY = r"""
"use strict";
let state = SEED >>> 0;
const rand = Math.random = () => ((state = (Math.imul(state,1664525)+1013904223)>>>0)/4294967296);
const PI=Math.PI, TAU=2*PI, add=(a,b)=>a.map((x,i)=>x+b[i]), sub=(a,b)=>a.map((x,i)=>x-b[i]),
 mul=(a,s)=>a.map(x=>x*s), dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0),
 cross=(a,b)=>a.map((_,i)=>a[(i+1)%3]*b[(i+2)%3]-a[(i+2)%3]*b[(i+1)%3]),
 unit=a=>mul(a,1/(Math.hypot(...a)||1)), mix=(a,b,t)=>add(mul(a,1-t),mul(b,t));
const materials=[], parts=[], hairs=[];
function mat(name,color,roughness,options={}) {
    return materials.push({name,color,roughness,...options})-1;
}
function mesh(m,P,F,smooth=true) { parts.push([m,P,F,smooth]); }
function strand(m,P,r) { hairs.push([m,P,Array.isArray(r)?r:P.map(()=>r)]); }
function surface(m,nu,nv,f,wrapU=true,wrapV=false,caps=false) {
    const U=nu+(!wrapU),V=nv+(!wrapV),P=[],F=[],rows=[];
    for(let j=0;j<V;j++) {
        const ring=Array.from({length:U},(_,i)=>f(i/nu,j/nv));
        if(wrapU && ring.every(p=>Math.hypot(...sub(p,ring[0]))<1e-7))
            rows.push(Array(U).fill(P.push(ring[0])-1));
        else rows.push(ring.map(p=>P.push(p)-1));
    }
    for(let j=0;j<nv;j++) for(let i=0;i<nu;i++) {
        const a=rows[j],b=rows[(j+1)%V],k=(i+1)%U;
        let face=[...new Set([a[i],a[k],b[k],b[i]])];
        if(face.length>=3) F.push(face);
    }
    if(caps&&wrapU&&!wrapV) {
        if(rows[0][0]!=rows[0][1]) F.push(rows[0].slice().reverse());
        if(rows[V-1][0]!=rows[V-1][1]) F.push(rows[V-1]);
    }
    mesh(m,P,F);
}
function frameZ(z) {
    const x=unit(cross(Math.abs(z[1])<.95?[0,1,0]:[0,0,1],z));
    return [x,cross(z,x)];
}
function revolve(m,profile,n=128,c=[0,0,0],axis=[0,0,1],closed=false) {
    const z=unit(axis),[x,y]=frameZ(z),d=profile.length-(!closed);
    surface(m,n,d,(u,v)=>{
        const [r,h]=profile[Math.round(v*d)];
        return add(add(c,mul(z,h)),add(mul(x,r*Math.cos(TAU*u)),mul(y,r*Math.sin(TAU*u))));
    },true,closed,!closed);
}
function oval(m,c,r,n=32,axis=[0,0,1]) {
    const z=unit(axis),[x,y]=frameZ(z);
    surface(m,n,Math.ceil(n/2),(u,v)=>{
        const a=u*TAU,b=PI*(v-.5);
        return add(c,add(mul(z,r[2]*Math.sin(b)),
            mul(add(mul(x,r[0]*Math.cos(a)),mul(y,r[1]*Math.sin(a))),Math.cos(b))));
    });
}
function tube(m,P,r,n=12,closed=false) {
    const N=P.length,d=N-(!closed);
    let x;
    const frames=P.map((p,i)=>{
        const z=unit(sub(P[i+1]||(closed?P[0]:p),P[i-1]||(closed?P[N-1]:p)));
        if(!x||Math.abs(dot(x,z))>.99999) x=frameZ(z)[0];
        const y=unit(cross(z,x));
        x=cross(y,z);
        return [x,y];
    });
    surface(m,n,d,(u,v)=>{
        const i=Math.round(v*d),[a,b]=frames[i];
        return add(P[i],mul(add(mul(a,Math.cos(TAU*u)),mul(b,Math.sin(TAU*u))),Array.isArray(r)?r[i]:r));
    },true,closed,!closed);
}
function medium(name,color,lo,hi,extinction,field,n=80) {
    if(!Number.isInteger(n)||n<8||n>128) throw Error("medium grid outside 8..128");
    const samples=new Uint8Array(n*n*n);
    const xyz=(i,a)=>lo[a]+(hi[a]-lo[a])*i/(n-1);
    for(let k=0,t=0;k<n;k++) for(let j=0;j<n;j++) for(let i=0;i<n;i++,t++){
        let v=field(xyz(i,0),xyz(j,1),xyz(k,2));
        samples[t]=Math.round(255*Math.sqrt(Math.min(1,Math.max(0,v))));
    }
    let packed="";
    for(let i=0;i<samples.length;i+=8192)
        packed+=String.fromCharCode(...samples.subarray(i,i+8192));
    const m=mat(name,color,1,{density:btoa(packed),extinction,n});
    const corners=Array.from({length:8},(_,i)=>lo.map((v,j)=>(i&(1<<j))?hi[j]:v));
    mesh(m,corners,[[0,2,3,1],[4,5,7,6],[0,1,5,4],[3,2,6,7],[2,0,4,6],[1,3,7,5]],false);
}
(function(){
PROGRAM
})();
JSON.stringify({materials,parts,hairs});
"""


def compile_plan(plan):
    import quickjs

    context = quickjs.Context()
    context.set_memory_limit(768 << 20)
    context.set_max_stack_size(1 << 20)
    context.set_time_limit(60)
    context.eval("delete globalThis.Date; delete globalThis.performance; delete globalThis.Atomics")
    program = GEOMETRY.replace("SEED", str(int(plan["seed"]))).replace("PROGRAM", plan["code"])
    return context.eval(program)


if __name__ == "__main__":
    plan = json.loads(Path("plan.json").read_text())
    try:
        data = compile_plan(plan)
        if not isinstance(data, str) or len(data) > 160_000_000:
            raise ValueError("Geometry exceeds packing budget")
        Path("parts.pending").write_text(data)
        Path("parts.pending").replace("parts.json")
    except Exception as error:
        print(str(error)[:500])
        sys.exit(1)
