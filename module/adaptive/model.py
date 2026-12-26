import os
"""Build semantic address recipes from an unmodified reference image.

Source RVAs identify training instructions only. Consumers resolve code in the
loaded image by symbols, instruction neighborhoods and corroborated call edges.
"""
from dataclasses import dataclass
from pathlib import Path
import struct,collections,bisect
from inspect_pair import Image,words
import rename

NAMED_CALL, OPERAND_SEQUENCE, BRANCH_DESTINATION, RELATIVE_SEQUENCE = range(6,10)
SCENE_FLOOR, SCENE_CEIL, SYMBOL_ENTRY, CALL_GUARD, CALL_RESUME = range(10,15)

def arm_mask(w,frames=True,fp_is_frame=True):
 if w&0x7c000000==0x14000000:return 0xfc000000
 if w&0xff000010==0x54000000:return 0xff00001f
 if w&0x7e000000==0x34000000:return 0xff00001f
 if w&0x7e000000==0x36000000:return 0xfff8001f
 if w&0x1f000000==0x10000000:return 0x9f00001f
 if w&0x3b000000==0x18000000:return 0xff00001f
 rn=(w>>5)&31;rd=w&31
 frame=rn in (15,31)or(fp_is_frame and rn==29)
 if w&0x3b000000==0x39000000:return 0xffffffff if frames and frame else 0xffc003ff
 if w&0x3b200000==0x38000000:return 0xffffffff if frames and frame else 0xffe00fff
 if w&0x3a000000==0x28000000:return 0xffffffff if frames and frame else 0xffc07fff
 if w&0x1f800000==0x12800000:return 0xffe0001f
 if w&0x1f000000==0x11000000:return 0xffffffff if frames and rn==rd and frame else 0xff8003ff
 return 0xffffffff

def control_mask(w,mask):
 # Only branch promotion/suppression uses operand-role matching. Injected
 # adapters always retain the exact register ABI in their address recipes.
 if w&0x7c000000==0x14000000 or w&0xff000010==0x54000000:return mask
 positions=[0,5]
 if w&0x1f000000 not in [0x11000000,0x10000000]and w&0x3b000000!=0x39000000 and w&0x3b200000!=0x38000000:positions.append(16)
 for shift in positions:
  reg=(w>>shift)&31
  if reg<=7:mask&=~(31<<shift)
 return mask

def branch_target(w,pc):
 if w&0x7c000000==0x14000000:bits,scale=26,0
 elif w&0xff000010==0x54000000 or w&0x7e000000==0x34000000:bits,scale=19,5
 elif w&0x7e000000==0x36000000:bits,scale=14,5
 else:return None
 v=(w>>scale)&((1<<bits)-1);v=v-(1<<bits)if v&(1<<(bits-1))else v
 return pc+v*4

def immediate(w):
 if w&0x1f800000==0x12800000:
  n=((w>>5)&65535)<<(((w>>21)&3)*16)
  if w&0x60000000==0:n=~n
  if not w>>31:n&=0xffffffff
  return n
 if w&0x1f000000==0x11000000:return ((w>>10)&4095)<<(12 if w&(1<<22)else 0)
 if w&0x3b000000==0x39000000:return ((w>>10)&4095)<<(w>>30)
 if w&0x3b200000==0x38000000:
  n=(w>>12)&511;return n-512 if n&256 else n
 if w&0x3a000000==0x28000000:
  v=(w>>26)&1;opc=(w>>30)&3;scale=(2+opc)if v else(2+(opc>>1))
  n=(w>>15)&127;return (n-128 if n&64 else n)<<scale
 raise ValueError(hex(w))

def edit_suffix(pattern,masks,target):
 # Target-prefix omission is free; both sequences must end at the core.
 prev=[0]*(len(target)+1)
 for i,(value,mask)in enumerate(zip(pattern,masks),1):
  cur=[i]
  for j,w in enumerate(target,1):cur.append(min(prev[j]+1,cur[-1]+1,prev[j-1]+(0 if value&mask==w&mask else 3)))
  prev=cur
 return prev[-1]

@dataclass
class Anchor:
 va:int
 owner:str
 offset:int
 before:int
 values:tuple
 masks:tuple
 mode:int=0
 dependency:int=-1
 qualifier:int=-1
 callee:str=""
 delta:int=0
 relations:tuple=()
 follow_helpers:bool=False
 # Constraint-only anchors read an operand; their registers are not ABI.
 free_renaming:bool=False
 # The renamed-window fallback is allowed only for self-identifying anchors.
 renamed_fallback:bool=False

class Model:
 def __init__(self,path):
  self.image=Image(path);self.anchors=[];self.by_va={};self.callers=collections.defaultdict(list)
  for base,data in self.image.loads:
   for i,w in enumerate(words(data[:len(data)//4*4])):
    if w&0xfc000000==0x94000000:self.callers[branch_target(w,base+i*4)].append(base+i*4)
 def owner_has_fp(self,image,symbol):
  if image.path.name=='libapp.so':return True
  lo,hi=image.extent(symbol)
  return rename.has_frame_pointer(words(image.read(lo,min(64,hi-lo))))
 def add(self,va,frames=None,control=False,window=None,qualify=True):
  if va in self.by_va:return self.by_va[va]
  s=self.image.owner(va);lo,hi=self.image.extent(s)
  if va in self.image.imports:s=(va,16,'@plt:'+self.image.imports[va]);lo,hi=va,va+16
  elif hi<=va:hi=va+44
  if frames is None:frames=not ('prepareIconLayers'in s[2]or'_buildLayersFromIconInfo'in s[2]or'_textStyleWithFontSize'in s[2])
  fp=self.owner_has_fp(self.image,s)if va not in self.image.imports else True
  before,after=(8,9)if control else(10,11)
  if control and s[2]=='IconComposer.applyStyle':before,after=2,1
  if window is not None:before,after=window
  start=max(lo,va-before*4);end=min(hi,va+after*4)
  values=words(self.image.read(start,end-start));masks=tuple(control_mask(w,arm_mask(w,frames,fp))if control else arm_mask(w,frames,fp)for w in values)
  a=Anchor(va,s[2],va-s[0],(va-start)//4,values,masks)
  index=len(self.anchors);self.by_va[va]=index;self.anchors.append(a)
  if control and s[2]=='MiuiWidgetGetxController.handleClick'and va in [0x1588534,0x158853c]:
   a.mode=2;a.callee='BlurUtilities.isGlassMaterialSupported';a.delta=-4 if va==0x1588534 else 4
  if control and s[2]=='TextureBox.paint':a.mode=3;a.delta=112
  if va in self.image.imports:a.mode=4;a.callee=self.image.imports[va]
  # Allocator/outlined stubs have no own Dart debug symbol. A named caller's
  # validated BL gives their entry without relying on a neighboring label.
  if a.mode==0 and va>=s[0]+s[1] and va in self.callers:
   choices=[]
   for pc in self.callers[va]:
    c=self.image.owner(pc)
    if pc<c[0]+c[1] and len(self.image.names[c[2]])==1:choices.append(pc)
   if choices:
    pc=min(choices,key=lambda p:abs(p-self.image.owner(p)[0]))
    a.dependency=self.add(pc);a.mode=1
  if qualify and len(self.image.names[s[2]])>1:
   for pc in self.callers[s[0]]:
    c=self.image.owner(pc)
    if c[2]!=s[2]and pc<c[0]+c[1]and len(self.image.names[c[2]])==1:
     a.qualifier=self.add(pc);break
  return index
 def named_call(self,va,callee,delta=0,follow_helpers=False,global_search=False):
  index=self.add(va,qualify=False);a=self.anchors[index]
  site=va-delta
  word=words(self.image.read(site,4))[0]
  assert word&0xfc000000==0x94000000
  assert branch_target(word,site) in {s[0]for s in self.image.names[callee]}
  a.mode=NAMED_CALL;a.callee=callee;a.delta=delta
  a.owner='' if global_search else self.image.owner(site)[2];a.follow_helpers=follow_helpers
  return index
 def call_guard(self,va,call):
  index=self.add(va,frames=False,qualify=False);a=self.anchors[index]
  a.mode=CALL_GUARD;a.dependency=call
  assert self.locate_guarded_call(self.image,self.anchors[call].va)[0]==va,hex(va)
  return index
 def call_resume(self,va,call):
  index=self.add(va,frames=False,qualify=False);a=self.anchors[index]
  a.mode=CALL_RESUME;a.dependency=call
  assert self.locate_guarded_call(self.image,self.anchors[call].va)[1]==va,hex(va)
  return index
 def locate_guarded_call(self,target,call):
  lo,hi=target.extent(target.owner(call))
  if not (lo<=call<hi):return None,None
  cond2=None;skip=None
  for pc in range(call-4,max(lo-4,call-28),-4):
   w=struct.unpack('<I',target.read(pc,4))[0]
   if (w&0x7c000000)==0x14000000 or w==0xd65f03c0:break
   if (w&0xff000010)==0x54000000 or (w&0x7e000000) in (0x34000000,0x36000000):
    t=branch_target(w,pc)
    if t is not None and call<t<hi:cond2=pc;skip=t
    break
  if cond2 is None:return None,None
  resume=cond2+4
  if resume>=call:return None,None
  has_x1=has_x2=False
  for pc in range(resume,call,4):
   w=struct.unpack('<I',target.read(pc,4))[0]
   if (w&0x7c000000)==0x14000000 or (w&0xff000010)==0x54000000 or (w&0x7e000000) in (0x34000000,0x36000000) or w==0xd65f03c0:return None,None
   if w in (0xaa0003e1,0xf8716ba1) or (w&0xffe00fff)==0xf84003a1:has_x1=True
   if w==0xf8716ba2 or (w&0xffe00fff)==0xf84003a2:has_x2=True
  if not (has_x1 and has_x2):return None,None
  guards=[]
  for pc in range(cond2-4,max(lo-4,cond2-52),-4):
   if pc+4>=cond2:continue
   w0,w1=struct.unpack('<2I',target.read(pc,8))
   if w0==0x6b16001f and (w1&0xff00001f)==0x54000000 and branch_target(w1,pc+4)==skip:guards.append(pc)
  if len(guards)!=1:return None,None
  return guards[0],resume
 def operand_sequence(self,va,start,masks,relations,follow_helpers=False):
  index=self.add(va);a=self.anchors[index]
  a.before=(va-start)//4;a.values=words(self.image.read(start,4*len(masks)));a.masks=tuple(masks)
  a.relations=tuple(relations);a.follow_helpers=follow_helpers;a.mode=OPERAND_SEQUENCE
  assert all((a.values[x]>>sx)&31==(a.values[y]>>sy)&31 for x,sx,y,sy in a.relations)
  return index
 def branch_destination(self,va,source,delta,window):
  dependency=self.add(source);index=self.add(va,frames=False,window=window);a=self.anchors[index]
  assert branch_target(words(self.image.read(source+delta,4))[0],source+delta)==va
  a.mode=BRANCH_DESTINATION;a.dependency=dependency;a.delta=delta
  return index
 def after_call(self,va,call,delta,window):
  index=self.add(va,frames=False,window=window);a=self.anchors[index]
  a.mode=RELATIVE_SEQUENCE;a.dependency=call;a.delta=delta
  return index
 def scene_mark(self,va,mode,delta):
  index=self.add(va);a=self.anchors[index]
  a.mode=mode;a.delta=delta
  return index
 def symbol_entry(self,va,extra_scalar_args=0):
  s=self.image.owner(va)
  assert va==s[0]and len(self.image.names[s[2]])==1,hex(va)
  if va in self.by_va:
   a=self.anchors[self.by_va[va]];a.mode=SYMBOL_ENTRY;a.before=0;a.values=();a.masks=();a.delta=extra_scalar_args
   return self.by_va[va]
  a=Anchor(va,s[2],0,0,(),(),mode=SYMBOL_ENTRY,delta=extra_scalar_args)
  index=len(self.anchors);self.by_va[va]=index;self.anchors.append(a)
  return index
 def helpers(self,image,owner,symbols):
  prefix=owner.rsplit('.',1)[0]+'.';seen={s[0]for s in symbols}
  for _ in range(2):
   added=[]
   for entry in symbols:
    lo,hi=image.extent(entry)
    for off,w in enumerate(words(image.read(lo,hi-lo))):
     if w&0xfc000000!=0x94000000:continue
     pc=branch_target(w,lo+off*4)
     child=image.owner(pc)
     if child[0]==pc and child[2].startswith(prefix)and pc not in seen:added.append(child);seen.add(pc)
   symbols+=added
   if not added:break
  return symbols
 def private_helpers(self,image,owner,symbols):
  if owner.startswith(('_Z','_R','@'))or'.'not in owner or len(symbols)>=64:return symbols
  prefix=owner.rsplit('.',1)[0]+'._';seen={s[0]for s in symbols}
  for s in image.symbols:
   if s[2].startswith(prefix)and s[0]not in seen:
    symbols.append(s);seen.add(s[0])
    if len(symbols)>=64:break
  return symbols
 def direct_callees(self,image,owners,symbols):
  seen={s[0]for s in symbols}
  for entry in owners:
   lo=entry[0];hi=lo+entry[1] if entry[1] else image.extent(entry)[1]
   for off,w in enumerate(words(image.read(lo,hi-lo))):
    if w&0xfc000000!=0x94000000:continue
    pc=branch_target(w,lo+off*4)
    if pc in seen:continue
    child=image.owner(pc)
    if child[0]==pc and child[2]:
     symbols.append(child);seen.add(pc)
     if len(symbols)>=64:return symbols
  return symbols
 def renamed(self,target,a,qualifier=None,removed=None):
  # Close candidates of the renamed-window search in the owner itself; sibling
  # helper prologues look alike. `removed` replaces one word by a NOP.
  scored=[]
  for symbol in target.named(a.owner,allow_cpp_path=a.free_renaming):
   if qualifier is not None and symbol[0]!=qualifier:continue
   base,end=target.extent(symbol);data=list(words(target.read(base,end-base)))
   fixed=rename.DART_FIXED if target.path.name=='libapp.so' else (rename.NATIVE_FP_FIXED if rename.has_frame_pointer(data) else rename.NATIVE_FIXED)
   if removed is not None and base<=removed<end:data[(removed-base)//4]=0xd503201f
   for i,w in enumerate(data):
    if not rename.step(a.values[a.before],w,a.masks[a.before],fixed,{},{}):continue
    lo=max(0,i-a.before-rename.BUDGET);segment=data[lo:i+len(a.values)-a.before+rename.BUDGET]
    cost=rename.align_cost(a.values,a.masks,a.before,segment,i-lo,fixed,rename.BUDGET,identity=not a.free_renaming)
    if cost is not None:scored.append((cost,base+i*4))
  if not scored:return set()
  best=min(c for c,_ in scored);return {v for c,v in scored if c<best+rename.MARGIN}
 def consensus_choice(self,target,a,choices,single_owner=False):
  if len(choices)==1:return next(iter(choices))
  if not choices or not a.free_renaming or not single_owner:return None
  values=set()
  for pc in choices:
   w=struct.unpack('<I',target.read(pc,4))[0]
   try:values.add(immediate(w))
   except ValueError:return None
  return min(choices) if len(values)==1 else None
 def resolve(self,target,index,cache=None):
  if cache is None:cache={}
  if index in cache:return cache[index]
  a=self.anchors[index];cache[index]=None
  if a.mode==SYMBOL_ENTRY:
   owners=target.named(a.owner,allow_cpp_path=False)
   if len(owners)==1:cache[index]=owners[0][0]
   return cache[index]
  if a.mode in (CALL_GUARD,CALL_RESUME):
   call=self.resolve(target,a.dependency,cache)
   if call is None:return None
   guard,resume=self.locate_guarded_call(target,call)
   cache[index]=guard if a.mode==CALL_GUARD else resume
   return cache[index]
  if a.mode in (NAMED_CALL,OPERAND_SEQUENCE):
   destinations={s[0]for s in target.names[a.callee]};matches=set()
   if a.mode==NAMED_CALL and not destinations:return None
   if a.mode==NAMED_CALL and not a.owner:
    core=a.values[a.before];mask=a.masks[a.before]
    for base,data in target.loads:
     for i,w in enumerate(words(data[:len(data)//4*4])):
      pc=base+i*4
      if w&0xfc000000==0x94000000 and branch_target(w,pc)in destinations:
       res=pc+a.delta
       if base<=res<=base+len(data)-4 and (struct.unpack('<I',target.read(res,4))[0]&mask)==(core&mask):matches.add(res)
    if len(matches)==1:cache[index]=next(iter(matches))
    return cache[index]
   owners=list(target.names[a.owner])
   functions=self.helpers(target,a.owner,list(owners))if a.follow_helpers else owners
   def scan_owner(symbol):
    lo,hi=target.extent(symbol)
    code=words(target.read(lo,hi-lo))
    for i,w in enumerate(code):
     pc=lo+i*4
     if a.mode==OPERAND_SEQUENCE:
      seq=code[i:i+len(a.values)]
      if len(seq)==len(a.values)and all((x&m)==(y&m)for x,y,m in zip(seq,a.values,a.masks))and all((seq[x]>>sx)&31==(seq[y]>>sy)&31 for x,sx,y,sy in a.relations):matches.add(pc+a.before*4)
     elif w&0xfc000000==0x94000000 and branch_target(w,pc)in destinations and lo<=pc+a.delta<=hi-4:matches.add(pc+a.delta)
   for index_in_range,symbol in enumerate(functions):
    if index_in_range==len(owners) and matches:break
    scan_owner(symbol)
   if a.follow_helpers and a.mode==OPERAND_SEQUENCE and not matches and owners:
    before_direct=len(functions)
    self.direct_callees(target,owners,functions)
    for symbol in functions[before_direct:]:scan_owner(symbol)
   if a.follow_helpers and not matches and owners:
    before_private=len(functions)
    self.private_helpers(target,a.owner,functions)
    for symbol in functions[before_private:]:scan_owner(symbol)
   if len(matches)==1:cache[index]=next(iter(matches))
   return cache[index]
  if a.mode in (BRANCH_DESTINATION,RELATIVE_SEQUENCE):
   source=self.resolve(target,a.dependency,cache)
   if source is None:return None
   branch=source+a.delta
   dest=branch_target(words(target.read(branch,4))[0],branch)if a.mode==BRANCH_DESTINATION else branch
   if dest>=a.before*4 if dest is not None else False:
    start=dest-a.before*4
    owners=list(target.names[a.owner]);owner_count=len(owners)
    self.helpers(target,a.owner,owners)
    if not any(target.extent(owner)[0]<=branch<target.extent(owner)[1]for owner in owners)and owner_count:
     self.private_helpers(target,a.owner,owners)
    for owner in owners:
     lo,hi=target.extent(owner)
     if not (lo<=branch<hi and lo<=start):continue
     def matches_at(at):
      if at+4*len(a.values)>hi:return False
      seq=words(target.read(at,4*len(a.values)))
      return all((x&m)==(y&m)for x,y,m in zip(seq,a.values,a.masks))and all(((seq[l]>>ls)&31)==((seq[r]>>rs)&31)for l,ls,r,rs in a.relations)
     matched=matches_at(start)
     if not matched and a.mode==BRANCH_DESTINATION and a.before==0:
      scan=start
      for _ in range(2):
       if scan+4>hi or (words(target.read(scan,4))[0]&0xffe00fe0)!=0xf84003a0:break
       scan+=4
       if matches_at(scan):matched=True;break
     if matched:cache[index]=dest
   return cache[index]
  if a.mode==5:
   marker=self.resolve(target,a.dependency,cache)
   if marker is None:return None
   destinations={s[0]for s in target.names[a.callee]};matches=[]
   owners=list(target.names[a.owner]);had_owner=bool(owners)
   self.helpers(target,a.owner,owners)
   def find_owner(start):
    for symbol in owners[start:]:
     lo,hi=target.extent(symbol)
     if lo<=marker<hi:return lo,hi
    return None
   containing=find_owner(0)
   if containing is None and had_owner:
    before_private=len(owners)
    self.private_helpers(target,a.owner,owners)
    containing=find_owner(before_private)
   if containing is not None:
    lo,hi=containing
    for pc in range(marker,hi,4):
     word=struct.unpack('<I',target.read(pc,4))[0]
     if word&0xfc000000==0x94000000 and branch_target(word,pc)in destinations:
      result=pc+a.delta;core=struct.unpack('<I',target.read(result,4))[0]
      if core&a.masks[a.before]==a.values[a.before]&a.masks[a.before]:matches.append(result)
      break
   if not had_owner or not destinations:
    for pc in range(marker,marker+0x200,4):
     word=struct.unpack('<I',target.read(pc,4))[0]
     if word&0xfc000000==0x94000000:
      result=pc+a.delta;core=struct.unpack('<I',target.read(result,4))[0]
      if core&a.masks[a.before]==a.values[a.before]&a.masks[a.before]:matches.append(result)
   if len(set(matches))==1:cache[index]=matches[0]
   return cache[index]
  if a.mode==4:
   matches=[va for va,name in target.imports.items()if name==a.callee]
   if len(matches)==1:cache[index]=matches[0]
   return cache[index]
  if a.mode==3:
   matches=[]
   for symbol in target.names[a.owner]:
    lo,hi=target.extent(symbol)
    for i,w in enumerate(words(target.read(lo,hi-lo))):
     if w&0xfc000000!=0x94000000:continue
     pc=lo+i*4;callee=branch_target(w,pc)
     try:first,second,third=struct.unpack('<3I',target.read(callee,12))
     except ValueError:continue
     if first&0xff80001f!=0xd2800002 or second&0xff80001f!=0xf2800002 or third&0xfc000000!=0x14000000:continue
     tag=immediate(first)|(((second>>5)&65535)<<(((second>>21)&3)*16))
     if (tag&255)==0x1c and ((tag>>8)&15)*16>=a.delta:matches.append(pc)
   if len(set(matches))==1:cache[index]=matches[0]
   return cache[index]
  if a.mode==2:
   destinations={s[0]for s in target.names[a.callee]};matches=[]
   for symbol in target.names[a.owner]:
    lo,hi=target.extent(symbol)
    for i,w in enumerate(words(target.read(lo,hi-lo))):
     pc=lo+i*4
     if w&0xfc000000==0x94000000 and branch_target(w,pc)in destinations:
      if any(struct.unpack('<I',target.read(pc+off,4))[0]&0xfff8001f!=0x37200000 for off in [-4,4]):continue
      result=pc+a.delta;instruction=struct.unpack('<I',target.read(result,4))[0]
      if instruction&a.masks[a.before]==a.values[a.before]&a.masks[a.before]:matches.append(result)
   if len(set(matches))==1:cache[index]=matches[0]
   return cache[index]
  if a.mode==1:
   pc=self.resolve(target,a.dependency,cache)
   if pc is None:return None
   out=branch_target(struct.unpack('<I',target.read(pc,4))[0],pc)
   # Require the allocator/outlined stub's first semantic words as well.
   if out is None:return None
   old=self.image.read(a.va,min(12,len(a.values)*4));new=target.read(out,len(old))
   if not all((x&arm_mask(x,False))==(y&arm_mask(x,False))for x,y in zip(words(old),words(new))):return None
   cache[index]=out;return out
  qualifier=None
  if a.qualifier>=0:
   pc=self.resolve(target,a.qualifier,cache)
   if pc is None:return None
   qualifier=branch_target(struct.unpack('<I',target.read(pc,4))[0],pc)
  candidates=[]
  # Small methods can delegate a color/style operation to a new private helper.
  owners=target.named(a.owner,allow_cpp_path=a.free_renaming)
  symbols=self.helpers(target,a.owner,list(owners))
  def scan_symbols(batch):
   for symbol in batch:
    if qualifier is not None and symbol[0]!=qualifier:continue
    base,end=target.extent(symbol);data=words(target.read(base,end-base))
    core=a.values[a.before];mask=a.masks[a.before]
    for i,w in enumerate(data):
     if w&mask!=core&mask:continue
     before=min(i,a.before+2);after=min(len(data)-i-1,len(a.values)-a.before-1+2)
     left=edit_suffix(a.values[:a.before],a.masks[:a.before],data[i-before:i])
     right=edit_suffix(tuple(reversed(a.values[a.before+1:])),tuple(reversed(a.masks[a.before+1:])),tuple(reversed(data[i+1:i+1+after])))
     if left+right<=2:candidates.append((left+right,base+i*4))
  scan_symbols(symbols)
  if not candidates and qualifier is None and owners:
   before_private=len(symbols)
   self.private_helpers(target,a.owner,symbols)
   scan_symbols(symbols[before_private:])
  exact={v for score,v in candidates if score==0};possible=exact or{v for score,v in candidates}
  if not possible and a.renamed_fallback:
   # Rebuilt code keeps its data flow while registers and nearby code change;
   # mirror the native resolver's renamed-window fallback.
   possible=self.renamed(target,a,qualifier)
  cache[index]=self.consensus_choice(target,a,possible,single_owner=len(owners)==1 and qualifier is None)
  return cache[index]
