import * as T from './assets/three.module.min.js';

const chevron=[[0,-.96],[.88,-.16],[.69,.14],[0,-.43],[-.69,.14],[-.88,-.16]];
// A shared two-link gait for both renderers. Bend the trailing knee and
// forearm in a run; keep the stance shoe planted rather than sliding in air.
export function personPose(a){
  const jog=a.state==='jog',walk=a.speed>0,wave=walk?Math.sin(a.phase):0,cycle=walk?Math.cos(a.phase):0;
  const next=([y,z],len,ang)=>[y-len*Math.cos(ang),z-len*Math.sin(ang)];
  const sides=[-1,1].map(s=>{
    const swing=s*wave*(jog?.75:.45),back=(walk?.12:0)+Math.max(0,s*cycle)*(jog?.98:.48);
    const hip=[.88,0],knee=next(hip,.41,swing),foot=next(knee,.39,swing-back);
    const arm=-s*wave*(jog?.68:.38),shoulder=[1.39,jog?-.075:-.02];
    const elbow=next(shoulder,.245,arm),hand=next(elbow,.235,arm+(jog?.95:.2));
    return {s,hip,knee,foot,shoulder,elbow,hand};
  });
  return {sides,jog,bob:.077-Math.min(...sides.map(l=>l.foot[0]))+(jog?.022*Math.abs(wave):0)};
}
export function arrowFace(p,y,scale){
  const c=Math.cos(p.yaw),s=Math.sin(p.yaw);
  return chevron.map(([x,z])=>[p.x+(c*x-s*z)*scale,y,p.z+(s*x+c*z)*scale]);
}
const tubes=(r,h)=>new T.CylinderGeometry(r,r,h,8);
function riderView(){
  const root=new T.Group(),fork=new T.Group(),wheels=[];root.add(fork);fork.position.z=-.54;
  const paints={};
  const mat=c=>paints[c]??=new T.MeshStandardMaterial({color:c,roughness:.65,metalness:.19});
  const tube=(g,a,b,r,col)=>{
    const p=new T.Vector3(...a),q=new T.Vector3(...b),v=q.clone().sub(p);
    const mesh=new T.Mesh(tubes(r,v.length()),mat(col));mesh.position.copy(p).lerp(q,.5);
    mesh.quaternion.setFromUnitVectors(new T.Vector3(0,1,0),v.normalize());g.add(mesh);
  };
  for(const [g,z] of [[fork,0],[root,.54]]){
    const pivot=new T.Group();pivot.position.set(0,.32,z);g.add(pivot);wheels.push(pivot);
    const rim=new T.Mesh(new T.TorusGeometry(.305,.022,7,28),mat('#2a3540'));rim.rotation.y=Math.PI/2;pivot.add(rim);
    for(let k=0;k<7;k++){const a=k*Math.PI/7,dy=.298*Math.sin(a),dz=.298*Math.cos(a);tube(pivot,[0,-dy,-dz],[0,dy,dz],.004,'#b0bbbd');}
  }
  const teal='#159a92',silver='#b3c8c7',rubber='#273539';
  tube(root,[0,.87,.17],[0,.34,.09],.038,teal);tube(root,[0,.34,.09],[0,.85,-.52],.045,teal);
  tube(root,[0,.32,.54],[0,.34,.09],.024,teal);tube(root,[0,.32,.54],[0,.77,.17],.022,teal);
  for(const s of [-1,1])tube(fork,[s*.045,.32,0],[s*.025,.78,.015],.018,teal);
  tube(fork,[0,.75,.015],[0,1.12,-.09],.027,silver);
  for(const s of [-1,1]){
    tube(fork,[0,1.12,-.09],[s*.29,1.16,-.17],.017,silver);
    tube(fork,[s*.29,1.16,-.17],[s*.38,1.17,-.11],.025,rubber);
    tube(fork,[s*.28,1.14,-.17],[s*.34,1.12,-.225],.008,silver);
    tube(fork,[s*.34,.97,-.44],[s*.26,.76,-.32],.009,rubber);
  }
  const meter=new T.Mesh(new T.BoxGeometry(.115,.038,.089),mat('#273f49'));meter.position.set(0,1.15,-.10);fork.add(meter);
  for(const y of [.83,.97])for(const z of [-.23,-.45])tube(fork,[-.32,y,z],[.32,y,z],.009,rubber);
  for(const x of [-.32,.32])tube(fork,[x,.97,-.23],[x,.97,-.45],.009,rubber);
  for(const x of [-.24,-.12,0,.12,.24])tube(fork,[x,.83,-.45],[x,.97,-.45],.005,rubber);
  root.visible=false;
  return {root,pose(b){root.visible=Boolean(b);if(!b)return;root.position.set(b.x,b.y,b.z);
    root.rotation.set(0,-b.yaw,0,'YXZ');root.rotateZ(-b.lean);root.rotateX(b.pitch);
    fork.rotation.y=-b.steer;for(const w of wheels)w.rotation.x=-b.travel/.305;}};
}

export function campusActors(scene,capacity=48){
  const group=new T.Group();group.name='行人、校巴和地面导向';scene.add(group);
  const bins={},counter={},palette=new Map(),helper=new T.Object3D();
  const solid=new T.MeshStandardMaterial({roughness:.86,flatShading:true});
  const lit=new T.MeshBasicMaterial(),box=new T.BoxGeometry(1,1,1);
  function bin(k,g,n,material=solid){
    const m=new T.InstancedMesh(g,material,n);m.instanceMatrix.setUsage(T.DynamicDrawUsage);
    m.frustumCulled=false;m.count=0;group.add(m);bins[k]=m;counter[k]=0;
  }
  bin('box',box,capacity*11+80);bin('head',new T.IcosahedronGeometry(.5,1),capacity*2);
  bin('body',new T.CylinderGeometry(.51,.42,1,7),capacity);
  bin('limb',new T.CylinderGeometry(.53,.44,1,6),capacity*8);
  const tyre=new T.CylinderGeometry(.5,.5,1,12);tyre.rotateZ(Math.PI/2);bin('wheel',tyre,20);
  bin('light',box,18,lit);
  const label=document.createElement('canvas');label.width=384;label.height=88;
  const ctx=label.getContext('2d');ctx.fillStyle='#e9e8c8';ctx.fillRect(0,0,384,88);
  ctx.fillStyle='#285955';ctx.fillRect(8,9,4,70);ctx.textBaseline='middle';ctx.textAlign='center';
  ctx.font='bold 39px "Microsoft YaHei",sans-serif';ctx.fillText('校 园 环 线',198,32);
  ctx.font='bold 16px sans-serif';ctx.fillText('J I N M I N G    /    C A M P U S   L O O P',198,67);
  const signage=new T.CanvasTexture(label);signage.colorSpace=T.SRGBColorSpace;
  bin('sign',new T.PlaneGeometry(1,1),8,new T.MeshBasicMaterial({map:signage}));
  const sm=document.createElement('canvas');sm.width=sm.height=32;const sc=sm.getContext('2d'),fade=sc.createRadialGradient(16,16,1,16,16,16);
  fade.addColorStop(0,'rgba(38,49,42,.46)');fade.addColorStop(.66,'rgba(38,49,42,.32)');fade.addColorStop(1,'rgba(38,49,42,0)');
  sc.fillStyle=fade;sc.fillRect(0,0,32,32);const shade=new T.PlaneGeometry(1,1);shade.rotateX(-Math.PI/2);
  bin('shade',shade,capacity+2,new T.MeshBasicMaterial({map:new T.CanvasTexture(sm),transparent:true,depthWrite:false,polygonOffset:true,polygonOffsetFactor:-1}));
  const arrow=new T.Shape();chevron.forEach(([x,z],i)=>i?arrow.lineTo(x,-z):arrow.moveTo(x,-z));arrow.closePath();
  const ag=new T.ShapeGeometry(arrow);ag.rotateX(-Math.PI/2);bin('arrow',ag,26,new T.MeshBasicMaterial({side:T.DoubleSide,polygonOffset:true,polygonOffsetFactor:-3,polygonOffsetUnits:-3}));
  const bike=riderView();scene.add(bike.root);
  const rgb=k=>{if(!palette.has(k))palette.set(k,new T.Color(k));return palette.get(k);};
  function drop(k,x,y,z,w,h,d,yaw,rx,c){
    const i=counter[k]++,m=bins[k];helper.position.set(x,y,z);helper.rotation.set(rx,-yaw,0,'YXZ');
    helper.scale.set(w,h,d);helper.updateMatrix();m.setMatrixAt(i,helper.matrix);m.setColorAt(i,rgb(c));
  }
  return {bike:b=>bike.pose(b),draw(world,arrows,ground,cam,night,walking){
    for(const k in counter)counter[k]=0;
    const part=(a,f,k,x,y,z,w,h,d,color,rx=0,facing=0)=>{
      const c=Math.cos(a.yaw),s=Math.sin(a.yaw),v=a.scale??1;
      drop(k,a.x+(x*c-z*s)*v,f+y*v,a.z+(x*s+z*c)*v,w*v,h*v,d*v,a.yaw+facing,rx,color);
    };
    if(world)for(const a of [...world.people,...world.buses]){
      if(!a.visible||(walking&&Math.hypot(a.x-cam.x,a.z-cam.z)>(a.kind==='bus'?360:165)))continue;
      const f=ground(a.x,a.z);
      if(a.kind==='bus'){
        const p=(...args)=>part(a,f,...args);
        p('shade',0,.021,0,2.8,1,6.25,'#ffffff');
        p('box',0,1.12,0,2.00,1.32,5.3,a.paint);p('box',0,1.91,0,1.96,.78,5.04,'#e3e7d7');
        p('box',0,2.35,0,2.04,.13,5.22,'#f3ecce');p('box',0,1.93,-2.53,1.72,.55,.055,'#253f4b');
        p('box',0,1.92,2.53,1.64,.49,.045,'#38515a');
        p('box',0,2.45,.42,1.21,.14,1.82,'#c5d0c7');
        for(const sign of [-1,1]){
          for(const z of [-1.72,-.59,.54,1.67])p('box',sign*.99,1.93,z,.056,.53,.99,'#5a7b85');
          p('box',sign*1.004,1.54,0,.022,.105,5.14,'#e7c987');
          p('sign',sign*1.024,1.16,.49,1.6,.37,1,'#ffffff',0,-sign*Math.PI/2);
          for(const z of [-1.62,1.63]){
            p('wheel',sign*.94,.405,z,.27,.8,.8,'#353e41');
            p('wheel',sign*1.079,.405,z,.042,.37,.37,'#afc0c0');
          }
          p('box',sign*1.08,2.02,-2.43,.22,.055,.09,'#8d9c96');p('box',sign*1.19,1.94,-2.43,.095,.20,.13,'#3b4f52');
          p('light',sign*.70,.91,-2.67,.32,.15,.052,night?'#ffdf8b':'#eee7bd');
          p('light',sign*.72,1.01,2.67,.19,.19,.045,'#ce6552');
        }
        p('box',1.024,1.39,-1.01,.044,1.53,.57,'#dedbc4');
        for(const z of [-1.15,-.88])p('box',1.056,1.43,z,.04,1.31,.20,'#4d6b73');
        p('sign',0,2.22,-2.562,1.09,.20,1,'#ffffff',0,Math.PI);
        p('box',0,1.21,-2.66,1.25,.085,.052,'#e2d09b');
      }else{
        const {jog,bob,sides}=personPose(a);
        const p=(...args)=>part(a,f+bob,...args),hair=['#39343c','#4d4037','#343738'][a.id%3];
        part(a,f,'shade',0,.016,0,.76,1,.69,'#ffffff');
        p('body',0,1.16,0,.42,.59,.29,a.shirt,jog?-.13:0);
        p('box',0,.89,.014,.31,.15,.22,'#495464');
        p('head',0,1.62,jog?-.07:-.009,.263,.31,.25,a.skin);p('head',0,1.71,jog?-.055:.008,.278,.19,.265,hair);
        if(jog)p('box',0,1.24,-.146,.15,.13,.012,'#eee3c8');
        else if(a.id%3!==2)p('box',0,1.18,.165,.26,.35,.12,'#58616b');
        const link=(x,upper,lower,w,d,col)=>{const y=upper[0]-lower[0],z=upper[1]-lower[1];
          p('limb',x,(upper[0]+lower[0])/2,(upper[1]+lower[1])/2,w,Math.hypot(y,z)+.025,d,col,Math.atan2(z,y));};
        for(const {s,hip,knee,foot,shoulder,elbow,hand} of sides){
          link(s*.093,hip,knee,.153,.19,'#455363');link(s*.098,knee,foot,.112,.12,jog?a.skin:'#4d5969');
          p('box',s*.098,foot[0]-.018,foot[1]-.052,.135,.096,.211,'#ede4cf');
          link(s*.214,shoulder,elbow,.125,.137,a.shirt);link(s*.222,elbow,hand,.087,.088,a.skin);
        }
      }
    }
    for(const p of arrows)drop('arrow',p.x,ground(p.x,p.z)+.31,p.z,walking?.95:2.4,1,walking?.95:2.4,p.yaw,0,'#fff19e');
    for(const [k,m] of Object.entries(bins)){m.count=counter[k];m.instanceMatrix.needsUpdate=true;if(m.instanceColor)m.instanceColor.needsUpdate=true;}
  }};
}
