// Enabled explicitly by the regression browser (?assertFrames=1). No scene
// traversal, logging or camera mutation is added to an ordinary visit.
export function createFrameAssertions({walkExtent,groundExtent,orbitReach,onSample=()=>{}}){
  let frame=0,lastKey='',lastDeep=-Infinity,failed=false;
  function inspect({camera,scene,mode,renderer,width,height,time}){
    frame++;
    const key=mode+':'+width+'x'+height;
    const deep=key!==lastKey||time-lastDeep>=1000;
    const where='renderer='+renderer+' mode='+mode+' frame='+frame;
    function fail(code,field,value){
      failed=true;
      const error=new Error(code+' '+field+'='+String(value)+' ('+where+')');
      error.name='CampusFrameAssertion';throw error;
    }
    function finite(v,field){if(!Number.isFinite(v))fail('NONFINITE',field,v);}
    function matrix(m,label){
      if(m?.elements?.length!==16)fail('MATRIX_SIZE',label,m?.elements?.length);
      for(let i=0;i<16;i++)if(!Number.isFinite(m.elements[i]))fail('NONFINITE',label+'['+i+']',m.elements[i]);
    }
    // Validate the pose after matrix synchronization, i.e. the one actually
    // passed to this draw. OrbitControls can otherwise replace it next tick.
    camera.updateMatrixWorld();
    const p=camera.position,q=camera.quaternion;
    for(const k of ['x','y','z'])finite(p[k],'camera.position.'+k);
    for(const k of ['x','y','z','w'])finite(q[k],'camera.quaternion.'+k);
    if(Math.abs(q.lengthSq()-1)>.002)fail('CAMERA_ROTATION','camera.quaternion.lengthSq',q.lengthSq());
    // Walk and chase cameras can sit just beyond the walking fence. The
    // orbital eye can be a full controls.maxDistance outside the ground.
    const orbit=mode==='orbit',xz=orbit?groundExtent+orbitReach:walkExtent+10;
    const top=orbit?groundExtent+orbitReach:walkExtent;
    if(Math.abs(p.x)>xz||Math.abs(p.z)>xz||p.y < -32||p.y>top)
      fail('CAMERA_BOUNDS','camera.position',p.toArray().join(',')+'; x/z ±'+xz+', y [-32,'+top+']');
    for(const k of ['near','far','fov','aspect'])finite(camera[k],'camera.'+k);
    if(!(camera.near>0&&camera.far>camera.near&&camera.fov>0&&camera.fov<180&&camera.aspect>0))
      fail('CAMERA_LENS','near,far,fov,aspect',[camera.near,camera.far,camera.fov,camera.aspect]);
    for(const k of ['matrixWorld','matrixWorldInverse','projectionMatrix','projectionMatrixInverse'])matrix(camera[k],'camera.'+k);
    if(camera.projectionMatrix.determinant()===0)fail('SINGULAR','camera.projectionMatrix',0);
    if(!deep)return;
    scene.updateMatrixWorld();
    let objects=0,instances=0;
    scene.traverseVisible(o=>{
      const label=(o.name||o.type)+'#'+o.id;objects++;
      matrix(o.matrix,label+'.matrix');matrix(o.matrixWorld,label+'.matrixWorld');
      if(!o.isInstancedMesh)return;
      if(!Number.isInteger(o.count)||o.count<0||o.count>o.instanceMatrix.count)
        fail('INSTANCE_COUNT',label+'.count',o.count);
      const a=o.instanceMatrix.array;instances+=o.count;
      for(let i=0;i<o.count*16;i++)if(!Number.isFinite(a[i]))fail('NONFINITE',label+'.instanceMatrix['+i+']',a[i]);
    });
    onSample({frame,mode,renderer,width,height,objects,instances});
    lastKey=key;lastDeep=time;
  }
  return {inspect,get failed(){return failed;}};
}
