import os
"""Build incompatible, ambiguous or migratable ELF fixtures to verify feature isolation."""
from pathlib import Path
import lzma,struct,sys
from inspect_pair import Image
from model import branch_target,immediate
import rename
def rename_range(lo,hi,old,new):
 # Rename one general register consistently, as another register allocation.
 for pc in range(lo,hi,4):
  at=offset(pc);word=struct.unpack_from('<I',raw,at)[0];roles=rename.roles(word);assert roles is not None,hex(pc)
  fields=[shift for bank,shift in roles[0]+roles[1]if bank==rename.GP]
  assert all((word>>shift)&31!=new for shift in fields),hex(pc)
  for shift in fields:
   if (word>>shift)&31==old:word=(word&~(31<<shift))|(new<<shift)
  struct.pack_into('<I',raw,at,word)
image=Image(sys.argv[1]);raw=bytearray(Path(sys.argv[1]).read_bytes());mode=sys.argv[2]
def offset(va):return next(s['p_offset']+va-s['p_vaddr']for s in image.elf.iter_segments()if s['p_type']=='PT_LOAD'and s['p_vaddr']<=va<s['p_vaddr']+s['p_filesz'])
if mode=='core-layout':
 at=offset(0xab1b94);w=struct.unpack_from('<I',raw,at)[0];struct.pack_into('<I',raw,at,(w&~(511<<12))|(0x4b<<12))
elif mode=='scene-view-layout':
 # Only the ceil arm loses the view-ID input (x7). Patching one arm would
 # let the Dart and native snapshot stages disagree.
 pc=0x1a7f22c
 at=offset(pc);word=struct.unpack_from('<I',raw,at)[0]
 bounds=immediate(struct.unpack('<I',image.read(0x1a7ef94,4))[0])
 assert word&0xffe00fff==0xf84003a7
 struct.pack_into('<I',raw,at,(word&~(511<<12))|((bounds&511)<<12))
elif mode=='maml-repaint-layout':
 # A changed compact-map cursor must stop the SF adapter before it reads
 # the repaint registry under the old Dart ABI.
 pc=image.names['_HashVMBase._usedData'][0][0]+4
 word=struct.unpack('<I',image.read(pc,4))[0]
 assert word==0xb8413020
 struct.pack_into('<I',raw,offset(pc),word+(4<<12))
elif mode=='sf-return-layout':
 # Losing the call edge makes the existing-layer exit ambiguous.
 pc=0x1c8979c
 word=struct.unpack('<I',image.read(pc,4))[0]
 reparent='RustLibApiImpl.crateApiRecentsSfAnimAgentSfAnimAgentReparentIconToHome'
 assert branch_target(word,pc)==image.names[reparent][0][0]
 struct.pack_into('<I',raw,offset(pc),0xd503201f)
elif mode=='detached-capture-identity':
 pc=image.names['_getHash'][0][0]+0x48
 assert struct.unpack('<I',image.read(pc,4))[0]==0xc85f7c02
 struct.pack_into('<I',raw,offset(pc),0xd503201f)
elif mode=='workspace-scroll-layout':
 pc=image.names['MamlVisibilitySignals.setScrolling'][0][0]+20
 assert struct.unpack('<I',image.read(pc,4))[0]==0xf81e83a2
 struct.pack_into('<I',raw,offset(pc),0xd503201f)
elif mode=='material-scene-layout':
 start,size,_=image.names['SceneAnimationSignalType._enumToString'][0]
 pc,=[pc for pc in range(start,start+size,4) if struct.unpack('<I',image.read(pc,4))[0]==0xb840f022]
 struct.pack_into('<I',raw,offset(pc),0xb8413022)
elif mode=='badge-layout':
 at=offset(0x188ce08);w=struct.unpack_from('<I',raw,at)[0];struct.pack_into('<I',raw,at,(w&~(511<<12))|(0x2f<<12))
elif mode=='widget-layout':
 pc=0xcd39a4;target=branch_target(struct.unpack('<I',image.read(pc,4))[0],pc);at=offset(target);w=struct.unpack_from('<I',raw,at)[0];struct.pack_into('<I',raw,at,w^(0x10<<5))
elif mode=='icon-layout':
 frame=image.names['ImageFilterGroup.processAll'][0][0]+8
 at=offset(frame);word=struct.unpack_from('<I',raw,at)[0]
 struct.pack_into('<I',raw,at,(word&~(4095<<10))|(0x168<<10))
elif mode=='preview-layout':
 # Preview and large icon glass fabricate buildDesktopIcon's frame; its size
 # is adapter ABI.
 frame=image.names['ShortcutIconWidget.buildDesktopIcon'][0][0]+8
 at=offset(frame);word=struct.unpack_from('<I',raw,at)[0];assert word&0xffc003ff==0xd10001ef
 struct.pack_into('<I',raw,at,(word&~(4095<<10))|(0x78<<10))
elif mode=='engine-layout':
 at=offset(0xc2fc28);w=struct.unpack_from('<I',raw,at)[0];struct.pack_into('<I',raw,at,(w&~(4095<<10))|(4<<10))
elif mode=='maml-outlined-move':
 # Another build numbers the outlined register save differently. Copy it
 # over an unrelated outlined helper and retarget parse_dom's prologue call.
 call=0x5182e8;helper=branch_target(struct.unpack('<I',image.read(call,4))[0],call)
 assert helper==0x5e7230 and image.read(call-4,4)==bytes.fromhex('fd7bbaa9')
 moved=0x5e6a94;assert image.owner(moved)[0]==moved and image.owner(moved)[1]>=28
 raw[offset(moved):offset(moved)+28]=image.read(helper,28)
 struct.pack_into('<I',raw,offset(call),0x94000000|(((moved-call)>>2)&0x3ffffff))
 raw[offset(helper):offset(helper)+28]=b'\x1f\x20\x03\xd5'*7
elif mode=='preview-renamed':
 # _buildIconItem keeps its closure context in another register. The context
 # layout and every adapter-facing value are unchanged.
 assert struct.unpack('<I',image.read(0x155ff58,4))[0]==0xaa0003e4
 rename_range(0x155ff58,0x156000c,4,9)
elif mode=='preview-patch-renamed':
 # The preview patch site reloads the receiver into another register. The
 # adapter replays that load with a fixed register, so this must not match.
 assert struct.unpack('<I',image.read(0x156014c,4))[0]==0xf85f83a4
 rename_range(0x156014c,0x156017c,4,9)
elif mode=='preview-frame-grown':
 # A larger _buildIconItem frame; adapters resume at its own return PCs and
 # read only its argument slots.
 at=offset(0x155ff0c);word=struct.unpack_from('<I',raw,at)[0];assert word==0xd101a1ef
 struct.pack_into('<I',raw,at,(word&~(4095<<10))|(0x78<<10))
elif mode=='maml-rebuilt-prologue':
 # A rebuilt library: Rust v0 crate hashes change, and the argument moves
 # after parse_dom's frame setup are outlined into a helper, which shifts the
 # remaining setup. The replayed entry (frame push, register save call) stays.
 entry=0x5182e4;setup=entry+12
 assert image.read(entry,12)==bytes.fromhex('fd7bbaa9d23b0394ff430fd1')
 moves=struct.unpack('<6I',image.read(setup,24))
 assert moves==(0xaa0103f4,0xaa0003f7,0x9100c3e0,0xaa0203e1,0xaa0203f3,0x9102a3f8)
 helper=0x5e6ae0;assert image.owner(helper)[0]==helper and image.owner(helper)[1]>=16
 raw[offset(helper):offset(helper)+16]=struct.pack('<4I',moves[0],moves[1],moves[5],0xd65f03c0)
 call=0x94000000|(((helper-setup)>>2)&0x3ffffff)
 raw[offset(setup):offset(setup)+24]=struct.pack('<6I',call,moves[2],moves[3],moves[4],0xd503201f,0xd503201f)
 debug=image.elf.get_section_by_name('.gnu_debugdata');inner=lzma.decompress(debug.data())
 old,new=b'Csa8pYFhUVu20_',b'Cs6cyGIkCd63u_';assert old in inner and new not in inner
 compressed=lzma.compress(inner.replace(old,new));new_offset=(len(raw)+7)&-8;raw.extend(b'\0'*(new_offset-len(raw)));raw.extend(compressed)
 outer_shoff=image.elf.header['e_shoff'];index=image.elf.get_section_index('.gnu_debugdata');struct.pack_into('<QQ',raw,outer_shoff+index*64+24,new_offset,len(compressed))
elif mode=='context-slot-shift':
 # An engine build with one more impeller::Context virtual before both
 # slots. The resolver must carry the moved slots to the GPU copy.
 for pc in (0xc53f20,0x6d4d18):
  at=offset(pc);word=struct.unpack_from('<I',raw,at)[0]
  assert word&0xffc003ff==0xf9400109
  struct.pack_into('<I',raw,at,word+(1<<10))
elif mode=='frame-info-layout':
 at=offset(0xd5dca0);word=struct.unpack_from('<I',raw,at)[0]
 assert immediate(word)==192
 struct.pack_into('<I',raw,at,word+(16<<5))
elif mode=='glass-cache-layout':
 at=offset(0xd557e0);word=struct.unpack_from('<I',raw,at)[0]
 assert word&0xffc003ff==0xf9400049 and immediate(word)==8
 struct.pack_into('<I',raw,at,(word&~(4095<<10))|(2<<10))
elif mode=='ambiguous':
 old=0xab1878;new=0xbf6a6c;raw[offset(new):offset(new)+36]=image.read(old,36)
 debug=image.elf.get_section_by_name('.gnu_debugdata');inner=bytearray(lzma.decompress(debug.data()))
 shoff=struct.unpack_from('<Q',inner,40)[0];count=struct.unpack_from('<H',inner,60)[0]
 for i in range(count):
  at=shoff+i*64;s=struct.unpack_from('<IIQQQQIIQQ',inner,at)
  if s[1]!=2:continue
  table=bytearray(inner[s[4]:s[4]+s[5]])
  entry=next(bytearray(table[n:n+24])for n in range(0,len(table),24)if struct.unpack_from('<Q',table,n+8)[0]==old)
  struct.pack_into('<Q',entry,8,new);table.extend(entry);new_offset=(len(inner)+7)&-8;inner.extend(b'\0'*(new_offset-len(inner)));inner.extend(table);struct.pack_into('<QQ',inner,at+24,new_offset,len(table));break
 compressed=lzma.compress(inner);new_offset=(len(raw)+7)&-8;raw.extend(b'\0'*(new_offset-len(raw)));raw.extend(compressed)
 outer_shoff=image.elf.header['e_shoff'];index=image.elf.get_section_index('.gnu_debugdata');struct.pack_into('<QQ',raw,outer_shoff+index*64+24,new_offset,len(compressed))
else:raise ValueError(mode)
Path(sys.argv[3]).write_bytes(raw);print('Created',mode,'feature isolation fixture',flush=True)
