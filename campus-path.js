import {cumulativeDistances} from './routing.js';

export function alongPath(points,metres,cum=cumulativeDistances(points)){
  const d=Math.max(0,Math.min(cum.at(-1),metres));
  let l=1,r=points.length-1;
  while(l<r){const m=(l+r)>>1;if(cum[m]<=d)l=m+1;else r=m;}
  const a=points[l-1],b=points[l],len=cum[l]-cum[l-1],u=len?(d-cum[l-1])/len:0;
  return {x:a[0]+u*(b[0]-a[0]),z:a[1]+u*(b[1]-a[1]),yaw:Math.atan2(b[0]-a[0],a[1]-b[1])};
}

// A moving train of ground arrows starts a few metres in front of the walker.
// Each arrow points along its own segment, including immediately after a turn.
export function groundGuide(points,progress,seconds,moving=true){
  if(!points?.length||progress?.arrived||progress?.offCourse)return [];
  const cum=cumulativeDistances(points),end=cum.at(-1),from=progress?.traveled??0;
  const gap=progress?4.5:Math.max(8,end/20),phase=moving?(seconds*2)%gap:0,arrows=[];
  for(let s=from+(progress?1.8:1)+phase;s<end-.65&&arrows.length<(progress?7:24);s+=gap)arrows.push(alongPath(points,s,cum));
  return arrows;
}

// Two approach slabs join the approaches to the existing flat Jiuzhang deck.
// Wheel contact and both renderers use the same four corners and grade.
export function bridgeApproaches(deck){
  if(!deck)return [];
  const mid=(a,b)=>[(a[0]+b[0])/2,(a[1]+b[1])/2];
  const west=mid(deck[0],deck[3]),east=mid(deck[1],deck[2]);
  const len=Math.hypot(east[0]-west[0],east[1]-west[1]),dx=(east[0]-west[0])/len,dz=(east[1]-west[1])/len;
  return [[deck[0],deck[3],-1],[deck[1],deck[2],1]].map(([a,b,s])=>{
    const ux=dx*s,uz=dz*s,span=5.6;
    const p=[a,b,[b[0]+ux*span,b[1]+uz*span],[a[0]+ux*span,a[1]+uz*span]];
    const face=p.map(([x,z],i)=>[x,i<2?1.055:.75,z]);
    const vx=b[0]-a[0],vz=b[1]-a[1],det=vx*uz-vz*ux;
    return {face,height(x,z){const xx=x-a[0],zz=z-a[1],u=(xx*uz-zz*ux)/det,t=(vx*zz-vz*xx)/det;
      return u>=0&&u<=1&&t>=0&&t<=span?1.055-.305*t/span:undefined;}};
  });
}

// The Jiuzhang crossing has two one-way carriageways. Start on the mapped
// near-side lane, not midway between the rails facing the centre planting.
export function bridgeRideStart(ramps,roads){
  if(!ramps.length)return null;
  const [a,b,c,d]=ramps[0].face,dx=b[0]-a[0],dz=b[2]-a[2],n=dx*dx+dz*dz;
  const target=[a[0]+.16*dx,a[2]+.16*dz];
  const ends=roads.filter(r=>r[4]).flatMap(r=>[r[0][0],r[0].at(-1)]);
  const near=ends.sort((p,q)=>Math.hypot(p[0]-target[0],p[1]-target[1])-Math.hypot(q[0]-target[0],q[1]-target[1]))[0];
  if(!near||Math.hypot(near[0]-target[0],near[1]-target[1])>4)return null;
  const t=Math.max(.1,Math.min(.9,((near[0]-a[0])*dx+(near[1]-a[2])*dz)/n));
  const x=d[0]+t*(c[0]-d[0]),z=d[2]+t*(c[2]-d[2]);
  const yaw=Math.atan2(a[0]+t*dx-x,z-a[2]-t*dz);
  return [x-2.6*Math.sin(yaw),z+2.6*Math.cos(yaw),yaw,-.08,67];
}
