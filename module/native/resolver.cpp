#include "resolver.hpp"
#include "../../adapters/transitions/capture_layout.h"
#include <algorithm>
#include <array>
#include <cstdio>
#include <cstring>
#include <set>
#include <sys/mman.h>
#include <unistd.h>
namespace hg {
static unsigned distance(const uint32_t *values,const uint32_t *masks,size_t count,const std::vector<uint32_t>&target){
 std::array<unsigned,48>previous{},current{};
 if(count>=48||target.size()>=48)return 99;
 for(size_t i=0;i<count;i++){
  current[0]=unsigned(i+1);
  for(size_t j=1;j<=target.size();j++)current[j]=std::min({previous[j]+1,current[j-1]+1,previous[j-1]+((values[i]&masks[i])==(target[j-1]&masks[i])?0u:3u)});
  previous=current;
 }
 return previous[target.size()];
}
void Locator::scan(const Anchor&a,uint64_t begin,uint64_t end,std::vector<uint32_t>&exact,std::vector<uint32_t>&elastic){
 if(end<begin||end-begin>0x4000000||!image_.at(begin,size_t(end-begin)))return;
 for(uint64_t pc=begin;pc+4<=end;pc+=4){
  if((image_.word(pc)&a.masks[a.before])!=(a.values[a.before]&a.masks[a.before]))continue;
  size_t left=std::min<size_t>((pc-begin)/4,a.before+2),right=std::min<size_t>((end-pc-4)/4,a.count-a.before-1+2);
  std::vector<uint32_t>before,after;
  for(size_t n=left;n;n--)before.push_back(image_.word(pc-n*4));
  for(size_t n=right;n;n--)after.push_back(image_.word(pc+n*4));
  std::array<uint32_t,32>rv{},rm{};size_t nr=a.count-a.before-1;
  for(size_t n=0;n<nr;n++){rv[n]=a.values[a.count-n-1];rm[n]=a.masks[a.count-n-1];}
  unsigned score=distance(a.values,a.masks,a.before,before)+distance(rv.data(),rm.data(),nr,after);
  if(!score)exact.push_back(uint32_t(pc));else if(score<=2)elastic.push_back(uint32_t(pc));
 }
}
/* Register allocation changes between builds of the same code. A window is
 * equivalent under a flow-sensitive renaming: non-register bits match under
 * the anchor masks, reads see the value the other side wrote, writes start a
 * new value, and ABI registers stay fixed. module/adaptive/rename.py mirrors
 * this code. */
namespace {
struct Field { uint8_t bank,shift; };
struct Roles { bool known=false;uint8_t reads=0,writes=0;Field read[3]{},write[3]{}; };
Roles roles(uint32_t w){
 Roles r;r.known=true;
 auto R=[&](bool write,uint8_t bank,std::initializer_list<uint8_t>shifts){for(uint8_t s:shifts){if(write)r.write[r.writes++]={bank,s};else r.read[r.reads++]={bank,s};}};
 if((w&0x7c000000)==0x14000000||(w&0xff000010)==0x54000000)return r;
 if((w&0x7e000000)==0x34000000||(w&0x7e000000)==0x36000000){R(false,0,{0});return r;}
 if((w&0xfe1ffc1f)==0xd61f0000||(w&0xfffffc1f)==0xd63f0000){R(false,0,{5});return r;}
 if((w&0xfffff01f)==0xd503201f||(w&0xfffff0ff)==0xd50330bf)return r;
 if((w&0x0a000000)==0x08000000){
  if((w&0x3ffffc00)==0x08dffc00){R(false,0,{5});R(true,0,{0});return r;}
  if((w&0x3ffffc00)==0x089ffc00){R(false,0,{5,0});return r;}
  if((w&0x3fff7c00)==0x085f7c00){R(false,0,{5});R(true,0,{0});return r;}
  if((w&0x3fe07c00)==0x08007c00){R(false,0,{5,0});R(true,0,{16});return r;}
  if((w&0x3fa07c00)==0x08a07c00){R(false,0,{5,16,0});R(true,0,{16});return r;}
  uint8_t bank=(w&(1u<<26))?1:0;
  if((w&0x3a000000)==0x28000000){
   bool load=w&(1u<<22),back=((w>>23)&3)==1||((w>>23)&3)==3;
   R(false,0,{5});if(back)R(true,0,{5});R(load,bank,{0,10});return r;
  }
  if((w&0x3b000000)==0x18000000){R(true,bank,{0});return r;}
  if(!bank&&(w&0x3b200c00)==0x38200000){R(false,0,{5,16});R(true,0,{0});return r;}
  bool reg=(w&0x3b200c00)==0x38200800;
  if((w&0x3b000000)==0x39000000||(w&0x3b200000)==0x38000000||reg){
   unsigned opc=(w>>22)&3;bool load=bank?(opc==1||opc==3):opc!=0;
   bool back=(w&0x3b200000)==0x38000000&&(((w>>10)&3)==1||((w>>10)&3)==3);
   R(false,0,{5});if(reg)R(false,0,{16});if(back)R(true,0,{5});R(load,bank,{0});return r;
  }
  r.known=false;return r;
 }
 if((w&0x1f000000)==0x10000000){R(true,0,{0});return r;}
 if((w&0x1f000000)==0x11000000||(w&0x1f800000)==0x12000000){R(false,0,{5});R(true,0,{0});return r;}
 if((w&0x1f800000)==0x12800000){if(((w>>29)&3)==3)R(false,0,{0});R(true,0,{0});return r;}
 if((w&0x1f800000)==0x13000000){if(((w>>29)&3)==1)R(false,0,{5,0});else R(false,0,{5});R(true,0,{0});return r;}
 if((w&0x1f800000)==0x13800000){R(false,0,{5,16});R(true,0,{0});return r;}
 if((w&0x1f000000)==0x0a000000||(w&0x1f000000)==0x0b000000){R(false,0,{5,16});R(true,0,{0});return r;}
 if((w&0x1fe00000)==0x1a400000){if(w&(1u<<11))R(false,0,{5});else R(false,0,{5,16});return r;}
 if((w&0x1fe00000)==0x1a000000||(w&0x1fe00000)==0x1a800000||(w&0x1fe00000)==0x1ac00000){R(false,0,{5,16});R(true,0,{0});return r;}
 if((w&0x5fe00000)==0x5ac00000){R(false,0,{5});R(true,0,{0});return r;}
 if((w&0x1f000000)==0x1b000000){R(false,0,{5,16,10});R(true,0,{0});return r;}
 if((w&0x5f200c00)==0x1e200800||(w&0x5f200c00)==0x1e200c00){R(false,1,{5,16});R(true,1,{0});return r;}
 if((w&0x5f20fc00)==0x1e202000){R(false,1,{5,16});return r;}
 if((w&0x5f207c00)==0x1e204000){R(false,1,{5});R(true,1,{0});return r;}
 if((w&0x5f20fc00)==0x1e200000){unsigned op=(w>>16)&7;bool to_fp=op==2||op==3||op==7;R(false,to_fp?0:1,{5});R(true,to_fp?1:0,{0});return r;}
 if((w&0xbfe0fc00)==0x0e003c00||(w&0xbfe0fc00)==0x0e002c00){R(false,1,{5});R(true,0,{0});return r;}
 if((w&0xffe0fc00)==0x4e001c00){R(false,0,{5});R(false,1,{0});R(true,1,{0});return r;}
 if((w&0xbfe0fc00)==0x0e000c00){R(false,0,{5});R(true,1,{0});return r;}
 if((w&0xbfe0fc00)==0x0e000400){R(false,1,{5});R(true,1,{0});return r;}
 if((w&0xffe08400)==0x6e000400){R(false,1,{5,0});R(true,1,{0});return r;}
 if((w&0x9f000400)==0x0f000400){R(true,1,{0});return r;}
 if((w&0xbf200400)==0x0e200400){R(false,1,{5,16});R(true,1,{0});return r;}
 if((w&0x5f201c00)==0x1e201000){R(true,1,{0});return r;}
 r.known=false;return r;
}
bool same_roles(const Roles&a,const Roles&b){
 if(a.known!=b.known||a.reads!=b.reads||a.writes!=b.writes)return false;
 for(unsigned i=0;i<a.reads;i++)if(a.read[i].bank!=b.read[i].bank||a.read[i].shift!=b.read[i].shift)return false;
 for(unsigned i=0;i<a.writes;i++)if(a.write[i].bank!=b.write[i].bank||a.write[i].shift!=b.write[i].shift)return false;
 return true;
}
struct Renaming {
 std::array<int8_t,64>forward,backward;
 Renaming(){forward.fill(-1);backward.fill(-1);}
};
bool rename_step(uint32_t a,uint32_t b,uint32_t mask,uint32_t fixed,Renaming&m){
 Roles ra=roles(a),rb=roles(b);
 if(!ra.known||!rb.known)return(a&mask)==(b&mask);
 if(!same_roles(ra,rb))return false;
 uint32_t regs=0;
 for(unsigned i=0;i<ra.reads;i++)regs|=31u<<ra.read[i].shift;
 for(unsigned i=0;i<ra.writes;i++)regs|=31u<<ra.write[i].shift;
 if((a&mask&~regs)!=(b&mask&~regs))return false;
 auto same=[&](const Field&f,bool write){
  unsigned x=(a>>f.shift)&31,y=(b>>f.shift)&31;
  if(f.bank==0&&(((fixed>>x)&1)||((fixed>>y)&1)))return x==y;
  int key=f.bank*32+int(x),value=f.bank*32+int(y);
  if(write){
   if(m.forward[key]>=0)m.backward[m.forward[key]]=-1;
   if(m.backward[value]>=0)m.forward[m.backward[value]]=-1;
   m.forward[key]=int8_t(value);m.backward[value]=int8_t(key);return true;
  }
  if(m.forward[key]>=0)return m.forward[key]==value;
  if(m.backward[value]>=0)return false;
  m.forward[key]=int8_t(value);m.backward[value]=int8_t(key);return true;
 };
 for(unsigned i=0;i<ra.reads;i++)if(!same(ra.read[i],false))return false;
 for(unsigned i=0;i<ra.writes;i++)if(!same(ra.write[i],true))return false;
 return true;
}
constexpr unsigned rename_budget=8,rename_margin=3;
// Indel cost aligning the anchor window (core fixed to data[at]) under a
// renaming; each cell keeps the cheapest path's renaming. Unmatched target
// words outside the matched span are free.
unsigned rename_cost(const Anchor&a,const std::vector<uint32_t>&data,size_t at,uint32_t fixed){
 // Adapters replay or resume with fixed registers: unless the anchor only
 // supplies an operand, every tracked value must be in its reference
 // register when the core instruction matches.
 auto identity=[](const Renaming&map){for(int i=0;i<64;i++)if(map.forward[size_t(i)]>=0&&map.forward[size_t(i)]!=i)return false;return true;};
 const size_t n=a.count,m=data.size(),core=a.before;const unsigned none=rename_budget+1;
 struct Cell { unsigned cost;bool started;Renaming map; };
 std::vector<Cell>cells((n+1)*(m+1),Cell{none,false,Renaming()});
 auto cell=[&](size_t i,size_t j)->Cell&{return cells[i*(m+1)+j];};
 for(size_t j=0;j<=at;j++)cell(0,j).cost=0;
 for(size_t i=0;i<=n;i++)for(size_t j=0;j<=m;j++){
  const Cell current=cell(i,j);if(current.cost>rename_budget)continue;
  if(i<n){
   if(j<m&&(i==core)==(j==at)&&(i<core)==(j<at)){
    Renaming map=current.map;
    if(rename_step(a.values[i],data[j],a.masks[i],fixed,map)&&(a.free_renaming||i!=core||identity(map))&&current.cost<cell(i+1,j+1).cost)cell(i+1,j+1)={current.cost,true,map};
   }
   if(i!=core&&(i<core)==(j<=at)&&current.cost+1<cell(i+1,j).cost)cell(i+1,j)={current.cost+1,current.started,current.map};
  }
  if(j<m&&!(j==at&&i<=core)){
   unsigned cost=current.cost+(current.started&&i<n?1:0);
   if(cost<cell(i,j+1).cost)cell(i,j+1)={cost,current.started,current.map};
  }
 }
 unsigned best=none;for(size_t j=0;j<=m;j++)best=std::min(best,cell(n,j).cost);
 return best;
}
bool has_frame_pointer(const ElfImage&image,uint64_t begin,uint64_t end){
 const uint64_t limit=std::min<uint64_t>(end,begin+64);
 for(uint64_t pc=begin;pc+4<=limit;pc+=4){
  uint32_t w=image.word(pc);
  if(w==0x910003fd||(w&0xff8003ff)==0x910003fd)return true;
 }
 return false;
}
}
void Locator::scan_renamed(const Anchor&a,uint64_t begin,uint64_t end,std::vector<std::pair<unsigned,uint32_t>>&scored) const{
 if(end<begin||end-begin>0x400000||!image_.at(begin,size_t(end-begin)))return;
 const uint32_t fixed=strcmp(program_.image,"libapp.so")
  ?((1u<<18)|(1u<<30)|(1u<<31)|(has_frame_pointer(image_,begin,end)?(1u<<29):0u))
  :((1u<<15)|(1u<<18)|(1u<<21)|(1u<<22)|(1u<<26)|(1u<<27)|(1u<<28)|(1u<<29)|(1u<<30)|(1u<<31));
 for(uint64_t pc=begin;pc+4<=end;pc+=4){
  Renaming probe;if(!rename_step(a.values[a.before],image_.word(pc),a.masks[a.before],fixed,probe))continue;
  uint64_t lo=std::max<uint64_t>(begin,pc>=uint64_t(a.before+rename_budget)*4?pc-uint64_t(a.before+rename_budget)*4:begin);
  uint64_t hi=std::min<uint64_t>(end,pc+uint64_t(a.count-a.before+rename_budget)*4);
  std::vector<uint32_t>data;for(uint64_t q=lo;q<hi;q+=4)data.push_back(image_.word(q));
  unsigned cost=rename_cost(a,data,size_t((pc-lo)/4),fixed);
  if(cost<=rename_budget)scored.emplace_back(cost,uint32_t(pc));
 }
}
static void append_class_helpers(const ElfImage&image,const char*name,std::vector<Symbol>&functions){
 std::set<uint64_t>seen;for(const auto&s:functions)seen.insert(s.value);
 std::string owner=name;size_t dot=owner.find_last_of('.');std::string prefix=dot==std::string::npos?owner+".":owner.substr(0,dot+1);
 for(unsigned depth=0;depth<2;depth++){
  auto previous=functions;size_t added=0;
  for(const auto&entry:previous)for(uint64_t pc=entry.value,end=image.symbol_end(entry);pc+4<=end;pc+=4){
   uint32_t w=image.word(pc);if((w&0xfc000000)!=0x94000000)continue;uint64_t target=branch_target(w,pc);
   if(seen.count(target))continue;
   const auto&all=image.symbols();auto candidate=std::lower_bound(all.begin(),all.end(),target,[](const Symbol&s,uint64_t address){return s.value<address;});
   for(;candidate!=all.end()&&candidate->value==target;++candidate)if(candidate->name.compare(0,prefix.size(),prefix)==0){functions.push_back(*candidate);seen.insert(target);added++;break;}
  }
  if(!added||functions.size()>32)break;
 }
}
static void append_private_class_helpers(const ElfImage&image,const char*name,std::vector<Symbol>&functions){
 if(!name||!strncmp(name,"_Z",2)||!strncmp(name,"_R",2)||name[0]=='@')return;
 std::string owner=name;size_t dot=owner.find_last_of('.');
 if(dot==std::string::npos||functions.size()>=64)return;
 std::string prefix=owner.substr(0,dot+1)+"_";
 std::set<uint64_t>seen;for(const auto&s:functions)seen.insert(s.value);
 for(const auto&s:image.symbols())if(!s.name.compare(0,prefix.size(),prefix)&&!seen.count(s.value)){
  functions.push_back(s);seen.insert(s.value);
  if(functions.size()>=64)break;
 }
}
static void append_direct_callees(const ElfImage&image,const std::vector<Symbol>&owners,size_t owner_count,std::vector<Symbol>&functions){
 std::set<uint64_t>seen;for(const auto&s:functions)seen.insert(s.value);
 const auto&all=image.symbols();
 for(size_t i=0;i<owner_count&&functions.size()<64;i++){
  const auto&entry=owners[i];
  uint64_t end=entry.size?entry.value+entry.size:image.symbol_end(entry);
  for(uint64_t pc=entry.value;pc+4<=end;pc+=4){
   uint32_t w=image.word(pc);if((w&0xfc000000)!=0x94000000)continue;
   uint64_t target=branch_target(w,pc);if(seen.count(target))continue;
   auto it=std::lower_bound(all.begin(),all.end(),target,[](const Symbol&s,uint64_t address){return s.value<address;});
   if(it!=all.end()&&it->value==target&&!it->name.empty()){
    functions.push_back(*it);seen.insert(target);
    if(functions.size()>=64)break;
   }
  }
 }
}
static bool locate_guarded_call(const ElfImage&image,uint64_t call,uint32_t&guard_out,uint32_t&resume_out){
 const auto&all=image.symbols();
 auto it=std::upper_bound(all.begin(),all.end(),call,[](uint64_t address,const Symbol&s){return address<s.value;});
 if(it==all.begin())return false;
 const Symbol&owner=*--it;
 uint64_t lo=owner.value,hi=image.symbol_end(owner);
 if(call<lo||call>=hi)return false;
 uint64_t cond2=0,skip=0;
 uint64_t back_limit=call>=lo+24?call-24:lo;
 for(uint64_t pc=call;pc>back_limit;){
  pc-=4;uint32_t w=image.word(pc);
  if((w&0x7c000000)==0x14000000||w==0xd65f03c0)break;
  if((w&0xff000010)==0x54000000||(w&0x7e000000)==0x34000000||(w&0x7e000000)==0x36000000){
   uint64_t target=branch_target(w,pc);
   if(target>call&&target<hi){cond2=pc;skip=target;}
   break;
  }
 }
 if(!cond2)return false;
 uint64_t resume=cond2+4;
 if(resume>=call)return false;
 bool has_x1=false,has_x2=false;
 for(uint64_t pc=resume;pc<call;pc+=4){
  uint32_t w=image.word(pc);
  if((w&0x7c000000)==0x14000000||(w&0xff000010)==0x54000000||(w&0x7e000000)==0x34000000||(w&0x7e000000)==0x36000000||w==0xd65f03c0)return false;
  if(w==0xaa0003e1||w==0xf8716ba1||(w&0xffe00fff)==0xf84003a1)has_x1=true;
  if(w==0xf8716ba2||(w&0xffe00fff)==0xf84003a2)has_x2=true;
 }
 if(!has_x1||!has_x2)return false;
 uint64_t guard=0,guard_limit=cond2>=lo+48?cond2-48:lo;
 unsigned guard_count=0;
 for(uint64_t pc=cond2;pc>guard_limit;){
  pc-=4;
  if(pc+4>=cond2)continue;
  uint32_t w0=image.word(pc),w1=image.word(pc+4);
  if(w0==0x6b16001f&&(w1&0xff00001f)==0x54000000&&branch_target(w1,pc+4)==skip){
   guard=pc;guard_count++;
  }
 }
 if(guard_count!=1)return false;
 guard_out=uint32_t(guard);resume_out=uint32_t(resume);
 return true;
}
const std::vector<Symbol>& Locator::widget_builders(){
 if(widget_scanned_)return widget_owners_;
 widget_scanned_=true;
 auto colors=image_.named("MiuiWidgetGetxController.getPassBlurBlendColors");
 auto glass=image_.named("MiuiWidgetContainer._buildGlassLightWrapper");
 auto support=image_.named("BlurUtilities.isGlassMaterialSupported");
 if(colors.size()==1&&glass.size()==1&&support.size()==1){
  // Anonymous builders occupy gaps in the Dart symbol table. Follow the
  // color lookup, paired material gates and wrapper in the same gap.
  const auto&symbols=image_.symbols();
  for(size_t i=0;i+1<symbols.size();i++){
   const auto&s=symbols[i];
   uint64_t start=s.value+s.size,end=symbols[i+1].value;
   if(start>=end||!image_.executable(start,end-start))continue;
   uint64_t color=0,exit=0;
   for(uint64_t pc=start;pc+4<=end;pc+=4){
    auto w=image_.word(pc);
    if((w&0xfc000000)!=0x94000000)continue;
    auto dest=branch_target(w,pc);
    if(dest==colors.front().value){color=pc;exit=0;}
    if(color&&dest==support.front().value&&pc+8<=end&&
       (image_.word(pc-4)&0xfff8001f)==0x37200000&&(image_.word(pc+4)&0xfff8001f)==0x37200000)
     exit=branch_target(image_.word(pc+4),pc+4);
    if(dest!=glass.front().value||exit<=pc||exit>end)continue;
    // The phone host clips animated and resting children inside this
    // branch. The pad host shares the gate but has different clipping.
    unsigned clips=0;
    for(uint64_t at=pc+4;at+32<=exit;at+=4){
     uint32_t test=image_.word(at);
     if((test&0xfff80000)==0x37200000&&branch_target(test,at)==at+32&&
        (image_.word(at+4)&0xfc000000)==0x94000000)clips++;
    }
    if(clips==2)widget_owners_.push_back({color,exit-color,s.name});
   }
  }
 }
 if(widget_owners_.empty())widget_owners_=image_.named("MiuiWidgetGetxController.handleClick");
 return widget_owners_;
}
void Locator::append_helpers(const char*name,std::vector<Symbol>&functions) const{
 append_class_helpers(image_,name,functions);
}
bool Locator::matches_sequence(const Anchor&a,uint64_t start) const{
 if(!image_.at(start,size_t(a.count)*4)||!image_.executable(start,size_t(a.count)*4))return false;
 for(unsigned i=0;i<a.count;i++)if((image_.word(start+i*4)&a.masks[i])!=(a.values[i]&a.masks[i]))return false;
 for(unsigned i=0;i<a.relation_count;i++){
  const auto&r=a.relations[i];
  if(((image_.word(start+r.left*4)>>r.left_shift)&31)!=((image_.word(start+r.right*4)>>r.right_shift)&31))return false;
 }
 return true;
}
uint32_t Locator::resolve(size_t index){
 if(index>=program_.anchor_count)return 0;
 if(resolved_[index]>=0)return uint32_t(resolved_[index]);
 resolved_[index]=0;const auto&a=program_.anchors[index];std::vector<uint32_t>exact,elastic;
 bool single_owner=false;
 if(a.mode==Anchor::SymbolEntry){
  auto owners=a.delta>0?image_.named_with_scalar_tail(a.owner,unsigned(a.delta)):image_.named(a.owner,false);
  if(owners.size()==1&&image_.executable(owners.front().value,16))exact.push_back(uint32_t(owners.front().value));
 }else if(a.mode==Anchor::CallGuard||a.mode==Anchor::CallResume){
  uint32_t call=resolve(size_t(a.dependency));if(!call)return 0;
  uint32_t guard=0,resume=0;
  if(locate_guarded_call(image_,call,guard,resume))exact.push_back(a.mode==Anchor::CallGuard?guard:resume);
 }else if(a.mode==Anchor::NamedCall||a.mode==Anchor::OperandSequence){
  std::set<uint64_t>destinations;
  for(const auto&symbol:image_.named(a.callee))destinations.insert(symbol.value);
  if(a.mode==Anchor::NamedCall&&destinations.empty())return 0;
  if(a.mode==Anchor::NamedCall&&(!a.owner||!a.owner[0])){
   for(const auto&segment:image_.segments()){
    if(!(segment.p_flags&PF_X))continue;
    uint64_t begin=segment.p_vaddr,end=segment.p_vaddr+segment.p_filesz;
    for(uint64_t pc=begin;pc+4<=end;pc+=4){
     uint32_t word=image_.word(pc);
     if((word&0xfc000000)!=0x94000000)continue;
     if(!destinations.count(branch_target(word,pc)))continue;
     uint64_t result=pc+a.delta;
     if(result>=begin&&result+4<=end&&image_.executable(result,4)&&(image_.word(result)&a.masks[a.before])==(a.values[a.before]&a.masks[a.before]))
      exact.push_back(uint32_t(result));
    }
   }
  }else{
   auto functions=image_.named(a.owner);size_t owner_count=functions.size();
   auto scan_owner=[&](const Symbol&owner){
    uint64_t end=image_.symbol_end(owner);
    for(uint64_t pc=owner.value;pc+4<=end;pc+=4){
     if(a.mode==Anchor::OperandSequence){
      if(pc+size_t(a.count)*4<=end&&matches_sequence(a,pc))exact.push_back(uint32_t(pc+a.before*4));
      continue;
     }
     uint32_t word=image_.word(pc);
     if((word&0xfc000000)!=0x94000000)continue;
     uint64_t callee=branch_target(word,pc);
     if(!destinations.count(callee))continue;
     uint64_t result=pc+a.delta;
     if(result>=owner.value&&result+4<=end&&image_.executable(result,4))exact.push_back(uint32_t(result));
    }
   };
   for(const auto&fn:functions)scan_owner(fn);
   if(a.follow_helpers&&exact.empty()&&owner_count){
    // A wrapper's direct implementation takes precedence over deeper
    // helpers that unbox unrelated colors with the same instructions.
    if(a.mode==Anchor::OperandSequence){
     std::vector<Symbol> direct;
     append_direct_callees(image_,functions,owner_count,direct);
     for(const auto&fn:direct)if(fn.name.compare(0,strlen(a.owner),a.owner)==0)scan_owner(fn);
    }
    if(exact.empty()){
     append_helpers(a.owner,functions);
     for(size_t i=owner_count;i<functions.size();i++)scan_owner(functions[i]);
    }
   }
   if(a.follow_helpers&&a.mode==Anchor::OperandSequence&&exact.empty()&&owner_count){
    size_t before_direct=functions.size();
    append_direct_callees(image_,functions,owner_count,functions);
    for(size_t i=before_direct;i<functions.size();i++)scan_owner(functions[i]);
   }
   if(a.follow_helpers&&exact.empty()&&owner_count){
    size_t before_private=functions.size();
    append_private_class_helpers(image_,a.owner,functions);
    for(size_t i=before_private;i<functions.size();i++)scan_owner(functions[i]);
   }
  }
 }else if(a.mode==Anchor::SceneFloor||a.mode==Anchor::SceneCeil){
  uint64_t mark=scene_marks_[a.mode-Anchor::SceneFloor];
  if(mark)exact.push_back(uint32_t(mark+a.delta));
 }else if(a.mode==Anchor::BranchDestination||a.mode==Anchor::RelativeSequence){
  uint32_t source=resolve(size_t(a.dependency));if(!source)return 0;
  uint64_t pc=uint64_t(source)+a.delta,dest=a.mode==Anchor::BranchDestination?branch_target(image_.word(pc),pc):pc;
  if(dest>=uint64_t(a.before)*4){
   uint64_t start=dest-uint64_t(a.before)*4;
   auto owners=image_.named(a.owner);size_t owner_count=owners.size();
   append_class_helpers(image_,a.owner,owners);
   bool has_pc=false;
   for(const auto&owner:owners)if(pc>=owner.value&&pc<image_.symbol_end(owner)){has_pc=true;break;}
   if(!has_pc&&owner_count)append_private_class_helpers(image_,a.owner,owners);
   for(const auto&owner:owners){
    uint64_t end=image_.symbol_end(owner);
    if(pc<owner.value||pc>=end||start<owner.value)continue;
    uint64_t scan=start;
    bool matched=scan+size_t(a.count)*4<=end&&matches_sequence(a,scan);
    if(!matched&&a.mode==Anchor::BranchDestination&&a.before==0){
     // A spilled value (such as the class ID) may be reloaded from a Dart
     // frame slot at the join block before the guarded sequence runs.
     for(unsigned skip=0;skip<2&&scan+4<=end&&(image_.word(scan)&0xffe00fe0)==0xf84003a0;skip++){
      scan+=4;
      if(scan+size_t(a.count)*4<=end&&matches_sequence(a,scan)){matched=true;break;}
     }
    }
    if(matched)exact.push_back(uint32_t(dest));
   }
  }
 }else if(a.mode==5){
  uint32_t marker=resolve(size_t(a.dependency));if(!marker)return 0;std::set<uint64_t>destinations;
  for(const auto&s:image_.named(a.callee))destinations.insert(s.value);
  auto owners=image_.named(a.owner);bool had_owner=!owners.empty();
  append_class_helpers(image_,a.owner,owners);
  auto find_owner=[&](size_t begin)->const Symbol*{
   for(size_t i=begin;i<owners.size();i++)if(marker>=owners[i].value&&marker<image_.symbol_end(owners[i]))return &owners[i];
   return nullptr;
  };
  const Symbol*containing=find_owner(0);
  if(!containing&&had_owner){
   size_t before_private=owners.size();
   append_private_class_helpers(image_,a.owner,owners);
   containing=find_owner(before_private);
  }
  if(containing){
   uint64_t end=image_.symbol_end(*containing);
   for(uint64_t pc=marker;pc+4<=end;pc+=4){uint32_t word=image_.word(pc);
    if((word&0xfc000000)==0x94000000&&destinations.count(branch_target(word,pc))){
     uint64_t result=pc+a.delta;if((image_.word(result)&a.masks[a.before])==(a.values[a.before]&a.masks[a.before]))exact.push_back(uint32_t(result));break;
    }
   }
  }
  if(!had_owner||destinations.empty())for(uint64_t pc=marker,end=marker+0x200;pc+4<=end&&image_.executable(pc,4);pc+=4){
   uint32_t word=image_.word(pc);if((word&0xfc000000)!=0x94000000||!image_.executable(branch_target(word,pc),4))continue;
   uint64_t result=pc+a.delta;if((image_.word(result)&a.masks[a.before])==(a.values[a.before]&a.masks[a.before]))scan(a,result>=uint64_t(a.before)*4?result-uint64_t(a.before)*4:0,result+uint64_t(a.count-a.before)*4,exact,elastic);
  }
 }else if(a.mode==4){uint64_t pc=image_.import_stub(a.callee);if(pc)exact.push_back(uint32_t(pc));
 }else if(a.mode==1){
  uint32_t caller=resolve(size_t(a.dependency));if(!caller)return 0;
  uint64_t target=branch_target(image_.word(caller),caller);if(!target||!image_.executable(target,12))return 0;
  bool valid=true;for(size_t n=0;n<std::min<size_t>(3,a.count-a.before);n++){
   uint32_t old=a.values[a.before+n],mask=instruction_mask(old,false);if((image_.word(target+n*4)&mask)!=(old&mask))valid=false;
  }
  if(valid)exact.push_back(uint32_t(target));
 }else if(a.mode==2||a.mode==3){
  std::set<uint64_t>destinations;for(const auto&s:image_.named(a.callee))destinations.insert(s.value);
  // An unnamed widget builder is attributed to the preceding symbol in
  // the Dart debug table. Find its new range through the host's blur calls.
  auto owners=a.mode==2?widget_builders():image_.named(a.owner);
  auto check_range=[&](uint64_t begin,uint64_t end,bool require_neighborhood){
   for(uint64_t pc=begin;pc+4<=end;pc+=4){
    uint32_t w=image_.word(pc);if((w&0xfc000000)!=0x94000000)continue;uint64_t target=branch_target(w,pc);
    if(a.mode==2){
     if((!destinations.empty()&&!destinations.count(target))||pc<4||!image_.at(pc-4,12)||(image_.word(pc-4)&0xfff8001f)!=0x37200000||(image_.word(pc+4)&0xfff8001f)!=0x37200000)continue;
     uint64_t result=pc+a.delta;if((image_.word(result)&a.masks[a.before])!=(a.values[a.before]&a.masks[a.before]))continue;
     if(require_neighborhood)scan(a,result>=uint64_t(a.before)*4?result-uint64_t(a.before)*4:0,result+uint64_t(a.count-a.before)*4,exact,elastic);
     else exact.push_back(uint32_t(result));
    }else{
     if(!image_.at(target,12))continue;uint32_t first=image_.word(target),second=image_.word(target+4),third=image_.word(target+8);
     if((first&0xff80001f)!=0xd2800002||(second&0xff80001f)!=0xf2800002||(third&0xfc000000)!=0x14000000)continue;
     uint64_t tag=uint64_t(instruction_immediate(first))|(uint64_t((second>>5)&65535)<<(((second>>21)&3)*16));
     if((tag&255)==0x1c&&int(((tag>>8)&15)*16)>=a.delta){
      if(require_neighborhood)scan(a,pc>=uint64_t(a.before)*4?pc-uint64_t(a.before)*4:0,pc+uint64_t(a.count-a.before)*4,exact,elastic);
      else exact.push_back(uint32_t(pc));
     }
    }
   }
  };
  for(const auto&symbol:owners)check_range(symbol.value,image_.symbol_end(symbol),false);
  if(owners.empty()||(a.mode==2&&destinations.empty()))for(const auto&segment:image_.segments())if(segment.p_flags&PF_X)check_range(segment.p_vaddr,segment.p_vaddr+segment.p_filesz,true);
 }else{
  uint64_t qualified=0;if(a.qualifier>=0){uint32_t pc=resolve(size_t(a.qualifier));if(!pc)return 0;qualified=branch_target(image_.word(pc),pc);}
  const bool widget=!strcmp(a.owner,"MiuiWidgetGetxController.handleClick");
  auto functions=widget?widget_builders():image_.named(a.owner,a.free_renaming);
  const size_t owner_count=functions.size();single_owner=owner_count==1&&!qualified;
  if(!widget)append_helpers(a.owner,functions);
  for(const auto&s:functions)if(!qualified||s.value==qualified)scan(a,s.value,image_.symbol_end(s),exact,elastic);
  if(!widget&&exact.empty()&&elastic.empty()&&!qualified&&owner_count){
   size_t before_private=functions.size();
   append_private_class_helpers(image_,a.owner,functions);
   for(size_t k=before_private;k<functions.size();k++)scan(a,functions[k].value,image_.symbol_end(functions[k]),exact,elastic);
  }
  if(functions.empty())for(const auto&segment:image_.segments())if(segment.p_flags&PF_X)scan(a,segment.p_vaddr,segment.p_vaddr+segment.p_filesz,exact,elastic);
  // A rebuilt function keeps its data flow while register allocation and
  // nearby code change. Accept only a unique best renamed window that is
  // clearly better than any other place in the owner itself; prologues of
  // sibling helpers look alike, so they are never searched here.
  if(a.renamed_fallback&&exact.empty()&&elastic.empty()&&owner_count){
   std::vector<std::pair<unsigned,uint32_t>>scored;
   for(size_t k=0;k<owner_count;k++)if(!qualified||functions[k].value==qualified)scan_renamed(a,functions[k].value,image_.symbol_end(functions[k]),scored);
   std::sort(scored.begin(),scored.end());
   // The runner-up must be clearly worse; otherwise report every close one.
   for(const auto&item:scored)if(item.first<scored.front().first+rename_margin)elastic.push_back(item.second);
  }
 }
 auto &choices=exact.empty()?elastic:exact;std::sort(choices.begin(),choices.end());choices.erase(std::unique(choices.begin(),choices.end()),choices.end());candidates_[index]=unsigned(choices.size());
 if(choices.size()==1){
  resolved_[index]=choices.front();
 }else if(choices.size()>1&&a.free_renaming&&single_owner){
  // Repeated inlined copies within one unique owner corroborate the offset when
  // every candidate decodes the identical immediate; cross-symbol duplicates or
  // any offset disagreement stay unresolved.
  bool consensus=true;int64_t value=0;
  for(size_t k=0;k<choices.size();k++){
   bool decoded=false;int64_t current=instruction_immediate(image_.word(choices[k]),&decoded);
   if(!decoded||(k&&current!=value)){consensus=false;break;}
   value=current;
  }
  if(consensus)resolved_[index]=choices.front();
 }
 return uint32_t(resolved_[index]);
}
uintptr_t adapter_address(const Resolved&result,uint32_t source){
 uintptr_t page=size_t(sysconf(_SC_PAGESIZE));uint32_t key=source&~uint32_t(page-1);
 auto it=std::lower_bound(result.adapter_pages.begin(),result.adapter_pages.end(),key,[](const auto&item,uint32_t at){return item.first<at;});
 return it!=result.adapter_pages.end()&&it->first==key?it->second+(source&(page-1)):0;
}
static uintptr_t reserve_near(uintptr_t base,size_t span){
 size_t page=size_t(sysconf(_SC_PAGESIZE));span=(span+page-1)&~(page-1);
 uintptr_t low=base>0x6000000?base-0x6000000:page,high=base+0x6000000;
 FILE*f=fopen("/proc/self/maps","re");if(!f)return 0;
 std::vector<uintptr_t>choices;uintptr_t cursor=low;char line[1536];unsigned long begin,end;
 while(fgets(line,sizeof(line),f)){
  if(sscanf(line,"%lx-%lx",&begin,&end)!=2||end<=low)continue;
  if(begin>high)begin=high;
  if(begin>cursor&&begin-cursor>=span)choices.push_back(cursor);
  cursor=std::max<uintptr_t>(cursor,end);if(cursor>=high)break;
 }
 fclose(f);if(cursor<high&&high-cursor>=span)choices.push_back(cursor);
 std::sort(choices.begin(),choices.end(),[&](uintptr_t a,uintptr_t b){return(a>base?a-base:base-a)<(b>base?b-base:base-b);});
 for(uintptr_t at:choices){
  // Linux MAP_FIXED_NOREPLACE reserves only an observed free gap.
  void*p=mmap((void*)at,span,PROT_NONE,MAP_PRIVATE|MAP_ANONYMOUS|0x100000,-1,0);
  if(p==MAP_FAILED)continue;if((uintptr_t)p==at)return at;munmap(p,span);
 }
 return 0;
}
static bool encode_relative(uint32_t old,uint64_t pc,uint64_t destination,uint8_t kind,uint32_t &out){
 int64_t delta=int64_t(destination)-int64_t(pc);out=old;
 if(kind==1||kind==2||kind==3){
  unsigned bits=kind==1?26:kind==2?19:14,shift=kind==1?0:5;
  if(delta%4||delta<-(int64_t(1)<<(bits+1))||delta>=(int64_t(1)<<(bits+1)))return false;
  uint32_t mask=((1u<<bits)-1)<<shift;out=(old&~mask)|((uint32_t(delta/4)&((1u<<bits)-1))<<shift);return true;
 }
 if(kind==4||kind==5){
  if(kind==5)delta=(int64_t(destination&~uint64_t(4095))-int64_t(pc&~uint64_t(4095)))/4096;
  if(delta<-(int64_t(1)<<20)||delta>=(int64_t(1)<<20))return false;
  uint32_t n=uint32_t(delta)&0x1fffff;out=(old&0x9f00001f)|((n&3)<<29)|((n>>2)<<5);return true;
 }
 if(kind==6){out=(old&~(4095u<<10))|(uint32_t(destination&4095)<<10);return true;}
 if(kind==7){unsigned scale=((old&(1u<<26))&&(old&(1u<<23)))?4:old>>30;uint32_t low=uint32_t(destination&4095);if(low&((1u<<scale)-1))return false;out=(old&~(4095u<<10))|((low>>scale)<<10);return true;}
 return false;
}
static bool add_widget_branch(const ElfImage&image,uintptr_t live,uint64_t pc,uintptr_t target,unsigned group,bool link,std::vector<Patch>&patches){
 uint32_t word=0;
 if(!target||!image.executable(pc,4)||!image.at(pc,4)||!encode_relative(link?0x94000000:0x14000000,live+pc,target,1,word))return false;
 Patch patch{};patch.address=live+pc;patch.size=4;patch.group=uint16_t(group);
 memcpy(patch.original,image.at(pc,4),4);memcpy(patch.bytes,&word,4);patches.push_back(patch);return true;
}
static std::vector<uint64_t> direct_calls(const ElfImage&image,const Symbol&owner,uint64_t callee){
 std::vector<uint64_t> calls;
 for(uint64_t pc=owner.value;pc+4<=owner.value+owner.size;pc+=4){
  uint32_t word=image.word(pc);
  if((word&0xfc000000)==0x94000000&&branch_target(word,pc)==callee)calls.push_back(pc);
 }
 return calls;
}
static bool named_widget_call(const ElfImage&image,const Symbol&owner,const char*name,uint32_t preceding=0){
 auto callees=image.named(name);
 if(callees.size()!=1)return false;
 auto calls=direct_calls(image,owner,callees.front().value);
 return calls.size()==1&&(!preceding||(calls.front()>=owner.value+8&&image.word(calls.front()-8)==preceding));
}
static bool dart_frame(const ElfImage&image,const Symbol&owner){
 return owner.size>=16&&image.executable(owner.value,owner.size)&&image.word(owner.value)==0xa9bf79fd&&image.word(owner.value+4)==0xaa0f03fd;
}

struct SceneFrame {
 std::array<uint64_t,2> marks{};
 int32_t layer=0,bounds=0,round=0,view=0;
};
static constexpr uint32_t fp_load=0xf84003a0,fp_store=0xf80003a0,fp_load_double=0xfc4003a0;
static int32_t frame_slot(uint32_t word,uint32_t opcode,int64_t size){
 if((word&0xffe00fe0)!=opcode)return 0;
 int64_t slot=instruction_immediate(word);
 return slot<0&&slot>=-size&&slot%8==0?int32_t(slot):0;
}

// Trace the return value of _resolveViewId through the boundary's tail call.
// Between the producer and the argument move, the compiler reloads other
// arguments from FP. A write to x0 or another call invalidates that proof.
static unsigned boundary_view_argument(const ElfImage&image,const Symbol&boundary,uint64_t producer,uint64_t consumer){
 if(consumer<=producer+4||!dart_frame(image,boundary))return 0;
 uint32_t move=image.word(consumer-4);
 unsigned reg=move&31;
 if((move&0xffffffe0)!=0xaa0003e0||reg<4||reg>7)return 0;
 for(uint64_t pc=producer+4;pc<consumer-4;pc+=4){
  uint32_t word=image.word(pc);
  if((word&0xffe00fe0)==fp_load_double)continue;
  if((word&0xffe00fe0)!=fp_load||(word&31)==0)return 0;
 }
 return reg;
}

static int32_t scene_view_slot(const ElfImage&image,uint64_t start,uint64_t end,int64_t frame,unsigned view_arg,const SceneFrame&scene){
 std::array<unsigned,32> origins{};
 for(unsigned i=0;i<origins.size();i++)origins[i]=i;
 int32_t view=0;
 bool layer_saved=false,bounds_saved=false,round_saved=false;
 for(uint64_t pc=start;pc<end;pc+=4){
  uint32_t word=image.word(pc);
  unsigned dest=word&31;
  if((word&0xfc000000)==0x94000000)break;
  if((word&0xffe0ffe0)==0xaa0003e0){origins[dest]=origins[(word>>16)&31];continue;}
  if(int32_t slot=frame_slot(word,fp_store,frame)){
   unsigned origin=origins[dest];
   if(slot==scene.layer)layer_saved=origin==1;
   if(slot==scene.bounds)bounds_saved=origin==2;
   if(slot==scene.round)round_saved=origin>=3&&origin<=7&&origin!=view_arg;
   if(origin==view_arg){
    if(view&&view!=slot)return 0;
    view=slot;
   }else if(view==slot)view=0;
   continue;
  }
  if(frame_slot(word,0xfc0003a0,frame)||(word==0xd503201f))continue; // stur dReg or nop
  if((word&0xff8003ff)==0x91000360||(word&0xffc003ff)==0xf9400000){origins[0]=31;continue;}
  return 0;
 }
 return layer_saved&&bounds_saved&&round_saved&&view!=scene.layer&&view!=scene.bounds&&view!=scene.round?view:0;
}

// Confirm that each native call receives the view ID from the same Dart
// slot. The caller may marshal additional register arguments before the BL.
static unsigned native_view_argument(const ElfImage&image,uint64_t start,uint64_t call,int64_t frame,int32_t view){
 unsigned argument=0,written=0;
 for(uint64_t pc=call;pc>start;){
  pc-=4;
  uint32_t word=image.word(pc);
  unsigned reg=word&31;
  int32_t slot=frame_slot(word,fp_load,frame);
  if(!slot&&(word&0xffffffe0)!=0x9100c2c0&&(word&0xffe0ffff)!=0xaa0003e1&&word!=0xd503201f)break;
  if(slot==view&&!(written&(1u<<reg))){
   if(argument||reg<4||reg>7)return 0;
   argument=reg;
  }
  if(word!=0xd503201f)written|=1u<<reg;
 }
 return argument;
}

static const char* locate_scene_frame(const ElfImage&image,SceneFrame&scene){
 auto owners=image.named("OffsetLayer.toImage"),builders=image.named("OffsetLayer._createSceneForImage");
 auto boundaries=image.named("RenderRepaintBoundary.toImage"),views=image.named("RenderRepaintBoundary._resolveViewId");
 auto rasters=image.named("_NativeScene.toImage");
 if(owners.size()!=1||builders.size()!=1||boundaries.size()!=1||views.size()!=1||rasters.size()!=1)
  return "scene call graph is missing or ambiguous";
 const auto&owner=owners.front();
 uint32_t reserve=image.word(owner.value+8);
 if(!dart_frame(image,owner)||(reserve&0xff8003ff)!=0xd10001ef)return "scene frame prologue changed";
 int64_t frame=instruction_immediate(reserve);
 auto create=direct_calls(image,owner,builders.front().value),raster=direct_calls(image,owner,rasters.front().value);
 auto produce_view=direct_calls(image,boundaries.front(),views.front().value);
 auto to_image=direct_calls(image,boundaries.front(),owner.value);
 if(create.size()!=1||raster.size()!=2||produce_view.size()!=1||to_image.size()!=1)
  return "scene call edges are missing or ambiguous";
 uint64_t call=create.front(),end=owner.value+owner.size;
 if(call<owner.value+24||call+20>=end)return "scene creation arguments moved out of the frame";
 uint32_t layer=image.word(call-12),bounds=image.word(call-8),ratio=image.word(call-4);
 scene.layer=frame_slot(layer,fp_load,frame);scene.bounds=frame_slot(bounds,fp_load,frame);
 uint32_t save_scene=image.word(call+8),round=image.word(call+12),branch=image.word(call+16);
 scene.round=frame_slot(round,fp_load,frame);
 if(!scene.layer||!scene.bounds||!scene.round||scene.layer==scene.bounds||
    scene.round==scene.layer||scene.round==scene.bounds||(layer&31)!=1||(bounds&31)!=2||
    !frame_slot(ratio,fp_load_double,frame)||(ratio&31)!=0||
    (image.word(call+4)&0xffffffe0)!=0xaa0003e0||
    (image.word(call+4)&31)!=(save_scene&31)||frame_slot(save_scene,fp_store,frame)!=scene.layer||
    (branch&0xfff80000)!=0x37200000||(branch&31)!=(round&31))
  return "scene layer, bounds or rounding slot is unproven";
 uint64_t ceil=branch_target(branch,call+16);
 if(raster[0]<=call+20||raster[0]+20>=ceil||ceil>=raster[1]||raster[1]+24>end)
  return "floor and ceil call paths are unproven";
 unsigned view_arg=boundary_view_argument(image,boundaries.front(),produce_view.front(),to_image.front());
 if(!view_arg)return "boundary view ID argument is unproven";
 scene.view=scene_view_slot(image,owner.value+12,call,frame,view_arg,scene);
 if(!scene.view)return "view ID spill is missing or ambiguous";

 uint64_t await=0;
 unsigned native_arg=0;
 for(unsigned i=0;i<2;i++){
  uint64_t pc=raster[i],begin=i?ceil:call+20;
  unsigned rounds=0;
  for(uint64_t at=begin;at<pc+16;at+=4){
   uint32_t word=image.word(at);
   rounds+=(word&0xfffffc00)==(i?0x9e680000u:0x9e700000u); // FCVTPS / FCVTMS
   int32_t slot=frame_slot(word,fp_store,frame);
   if(slot==scene.bounds||slot==scene.view)return "scene bounds or view ID overwritten before writeback";
  }
  unsigned arg=native_view_argument(image,begin,pc,frame,scene.view);
  if(rounds!=2||!arg||(i&&arg!=native_arg))return "native scene view ID or rounding path changed";
  native_arg=arg;
  uint32_t wait=image.word(pc+12),store=image.word(pc+16),resume=image.word(pc+20);
  uint64_t destination=branch_target(wait,pc+12);
  int32_t slot=frame_slot(store,fp_store,frame);
  if(image.word(pc+4)!=0xaa0003e1||(image.word(pc+8)&31)!=1||!frame_slot(image.word(pc+8),fp_store,frame)||
     (wait&0xfc000000)!=0x94000000||!image.executable(destination,4)||(i&&destination!=await)||
     !slot||(store&31)!=0||slot==scene.layer||slot==scene.view||
     frame_slot(resume,fp_load,frame)!=scene.layer||(resume&31)!=2)
   return "scene image writeback is unproven";
  await=destination;
  scene.marks[i]=pc+16;
 }
 return nullptr;
}
// Replace the renderer's own ColorFilter construction. Wrapping its final
// widget would apply the matrix twice when an ImageView or TextView already
// owns the filter, and would also change the cached raster path.
static bool plan_vector_filters(const ElfImage&image,uintptr_t live,uintptr_t filter,std::vector<Patch>&out){
 auto matrices=image.named("FlutterDisableImageView.disabledColorFilter");
 if(matrices.size()!=1||!filter)return false;
 uint64_t allocate=0;
 const auto&factory=matrices.front();
 for(uint64_t pc=factory.value;pc+12<=factory.value+factory.size;pc+=4){
  uint32_t word=image.word(pc);
  if((word&0xfc000000)!=0x94000000||(image.word(pc+4)&0xffc003ff)!=0x91400361||
     (image.word(pc+8)&0xffc003ff)!=0xf9400021)continue;
  if(allocate)return false;
  allocate=branch_target(word,pc);
 }
 if(!allocate)return false;
 std::vector<Patch>patches;
 for(const char*name:{"_VectorDrawableBoxState._buildLiveCached","_VectorDrawableBoxState._renderScene"}){
  auto owners=image.named(name);
  if(owners.size()!=1||!dart_frame(image,owners.front())||!named_widget_call(image,owners.front(),"_VectorDrawableBoxState._resolveTintColor"))return false;
  const auto&owner=owners.front();uint64_t end=owner.value+owner.size;
  uint64_t select=0,call=0,join=0;
  for(uint64_t pc=owner.value+4;pc+64<=end;pc+=4){
   uint32_t nonnull=image.word(pc),skip=image.word(pc+8);
   if(image.word(pc-4)!=0x6b16001f||nonnull!=0x54000061||image.word(pc+4)!=0xaa1603e3||
      (skip&0xfc000000)!=0x14000000)continue;
   uint64_t block=branch_target(nonnull,pc),result=branch_target(skip,pc+8);
   if(result<=block+32||result>block+80||result>=end||image.word(result-4)!=0xaa0103e3)continue;
   uint64_t at=result-36;uint32_t word=image.word(at);
   if(at<block||(word&0xfc000000)!=0x94000000||branch_target(word,at)!=allocate||
      image.word(at+4)!=0xaa0003e1||image.word(at+12)!=0xb8007020||
      (image.word(at+20)&0xffffffe0)!=0xb800b020||
      (image.word(at+24)&0xffffffe0)!=0xd2800020||
      (image.word(at+28)&0xffffffe0)!=0xf8013020||
      (image.word(at+24)&31)!=(image.word(at+28)&31))continue;
   if(call)return false;
   select=pc;call=at;join=result;
  }
  if(!call||!add_widget_branch(image,live,select,live+branch_target(image.word(select),select),HG_WIDGET_VECTOR,false,patches)||
     !add_widget_branch(image,live,call,filter,HG_WIDGET_VECTOR,true,patches))return false;
  uint32_t words[]={0xaa0003e3,0}; // mov x3,x0, then the original output join
  if(!encode_relative(0x14000000,live+call+8,live+join,1,words[1]))return false;
  Patch patch{};patch.address=live+call+4;patch.size=sizeof(words);patch.group=HG_WIDGET_VECTOR;
  memcpy(patch.original,image.at(call+4,patch.size),patch.size);
  memcpy(patch.bytes,words,patch.size);patches.push_back(patch);
 }
 out.insert(out.end(),patches.begin(),patches.end());return true;
}
static bool plan_compound_wrapping(const ElfImage&image,uintptr_t live,const WidgetWrap&wrap,Resolved&out){
 std::vector<Patch>patches;
 const char*name="_FlutterTextViewState._applyDrawableTint";
 auto owners=image.named(name),callers=image.named("_FlutterTextViewState._buildCompoundDrawableWidget");
 // Wrap the caller's original Widget in x2 before the provider tint runs.
 if(!(owners.size()==1&&callers.size()==1&&dart_frame(image,owners.front())&&
     named_widget_call(image,callers.front(),name,0xaa0003e2)&&
     named_widget_call(image,owners.front(),"_FlutterTextViewState._tintedCompoundCopy")&&
     add_widget_branch(image,live,owners.front().value,adapter_address(out,wrap.compound),HG_WIDGET_COMPOUND,false,patches)))return false;
 uint64_t call=out.addresses[size_t(wrap.call_anchor)];
 if(!call||!add_widget_branch(image,live,call,adapter_address(out,wrap.dispatch),HG_WIDGET_COMPOUND,true,patches)||
    !add_widget_branch(image,live,call+4,adapter_address(out,wrap.resume),HG_WIDGET_COMPOUND,false,patches))return false;
 out.patches.insert(out.patches.end(),patches.begin(),patches.end());
 return true;
}
static bool plan_background_filter(const ElfImage&image,uintptr_t live,uint64_t call,uintptr_t adapter,std::vector<Patch>&out){
 auto contents=image.named("_ImageViewState._buildContent");
 auto backgrounds=image.named("_ImageViewState._buildBackgroundOnly");
 auto trees=image.named("_ImageViewState._buildImageContentTree");
 if(contents.size()!=1||backgrounds.size()!=1||trees.size()!=1||
    image.named("RenderViewDecorationMixin._paintDrawableAt").empty()||
    !image.named("_ImageViewState._buildBackgroundOnlyFuture").empty())return false;
 const auto&content=contents.front();const auto&tree=trees.front();
 if(!dart_frame(image,content)||!dart_frame(image,tree)||
    call<tree.value+0x24||call+8>tree.value+tree.size||
    image.word(tree.value+0x10)!=0xf81f03a1||image.word(call-4)!=0xf87e7abe||image.word(call)!=0xd63f03c0||
    image.word(content.value+12)!=0x9100c2c0||image.word(content.value+0x28)!=0xb803b060)return false;
 unsigned routes=0;
 for(uint64_t pc=content.value+20;pc+16<=content.value+content.size;pc+=4){
  uint32_t word=image.word(pc);
  if((word&0xfc000000)!=0x94000000||branch_target(word,pc)!=backgrounds.front().value)continue;
  bool first=image.word(pc-20)==0x910082c8&&image.word(pc-16)==0xb803b088&&image.word(pc-12)==0xaa0403e1;
  bool second=image.word(pc-20)==0x910082c2&&image.word(pc-16)==0xb803b002&&image.word(pc-8)==0xaa0003e1;
  if((!first&&!second)||image.word(pc+4)!=0xaa1d03ef||image.word(pc+12)!=0xd65f03c0)return false;
  routes++;
 }
 if(routes!=2||!adapter)return false;
 uint32_t words[]={0xf87e7ab1,0}; // ldr x17,[x21,x30,lsl #3]; bl adapter
 if(!encode_relative(0x94000000,live+call,adapter,1,words[1]))return false;
 Patch patch{};patch.address=live+call-4;patch.size=sizeof(words);patch.group=HG_WIDGET_ARTWORK;
 memcpy(patch.original,image.at(call-4,patch.size),patch.size);
 memcpy(patch.bytes,words,patch.size);out.push_back(patch);
 return true;
}
static bool plan_widget_layout_density(const ElfImage&image,uintptr_t live,std::vector<Patch>&out){
 const char*physical_name="DensitySemantics.physicalDensity";
 auto layout=image.named("DensitySemantics.layoutDensity"),physical=image.named(physical_name);
 auto dimension=image.named("DensitySemantics.dimensionDensity");
 if(layout.size()!=1||dimension.size()!=1||physical.size()!=1||!named_widget_call(image,layout.front(),physical_name)||
    !named_widget_call(image,dimension.front(),physical_name))return false;
 // The earlier Android layout path divided physical dimensions by the
 // provider density divided by the host scale. The newer layout helper
 // accepts provider density directly; its physical fallback keeps the ratio.
 const uint64_t destination=physical.front().value;
 if(image.word(destination)!=0x4ea11c3f||image.word(destination+4)!=0x4ea01c01||
    image.word(destination+8)!=0x4ebf1fe0)return false;
 bool divides=false;
 for(uint64_t pc=destination+12;pc+8<=destination+physical.front().size;pc+=4)
  divides|=image.word(pc)==0x1e611802&&image.word(pc+4)==0x4ea21c40;
 if(!divides)return false;
 std::vector<Patch>patches;
 const std::pair<const char*,uint64_t> callers[]={
  {"FrbTypedArrayAdapter.getLayoutDimension",layout.front().value},
  {"FrbTypedArrayAdapter.getLayoutDimensionPixelSize",layout.front().value},
  {"FrbTypedArrayAdapter._layoutDensity",layout.front().value},
  {"FrbTypedArrayAdapter.getDimensionPixelSize",dimension.front().value},
  {"FrbTypedArrayAdapter.getDimensionPixelOffset",dimension.front().value},
 };
 for(const auto&caller:callers){
  auto owners=image.named(caller.first);
  if(owners.size()!=1)return false;
  const auto&owner=owners.front();size_t before=patches.size();
  for(uint64_t pc=owner.value;pc+4<=owner.value+owner.size;pc+=4){
   uint32_t word=image.word(pc);
   if((word&0xfc000000)==0x94000000&&branch_target(word,pc)==caller.second&&
      !add_widget_branch(image,live,pc,live+destination,4,true,patches))return false;
  }
  if(patches.size()==before)return false;
 }
 out.insert(out.end(),patches.begin(),patches.end());return true;
}
// Some launchers added a bitmap cache ahead of the attached boundary. Its
// image can contain an old calendar/clock frame and lacks the current glass.
// Discover the cache guard from the current control flow, including its
// cached-image flag, so both hits and misses use the existing live capture.
static bool prefer_live_boundary(const ElfImage&image,uintptr_t live,const char*name,std::vector<Patch>&patches,std::string&diagnostic){
 auto functions=image.named(name),captures=image.named("RenderRepaintBoundary.toImage");
 auto caches=image.named("BigIconGetUtil.loadFlightImage");
 if(functions.size()!=1||captures.empty())return false;
 append_class_helpers(image,name,functions);
 std::vector<uint64_t>calls;
 std::vector<std::pair<uint64_t,uint64_t>>guards;
 bool has_cache=false;
 auto scan_range=[&](size_t begin,size_t finish){
  for(size_t i=begin;i<finish;i++){
   const auto&fn=functions[i];uint64_t end=image.symbol_end(fn);
   std::vector<uint64_t>fn_calls;
   for(uint64_t pc=fn.value;pc+4<=end;pc+=4)if((image.word(pc)&0xfc000000)==0x94000000){
    uint64_t target=branch_target(image.word(pc),pc);
    for(const auto&s:captures)if(target==s.value){fn_calls.push_back(pc);calls.push_back(pc);break;}
    for(const auto&s:caches)if(target==s.value){has_cache=true;break;}
   }
   for(uint64_t capture:fn_calls){
    for(uint64_t pc=std::max(fn.value+4,capture>128?capture-128:0);pc+4<capture;pc+=4){
     uint32_t branch=image.word(pc);if((branch&0xff00001f)!=0x54000001||image.word(pc-4)!=0x6b16001f)continue;
     uint64_t target=branch_target(branch,pc);if(target<=capture||target>=end)continue;
     for(uint64_t at=std::max(fn.value,pc>32?pc-32:0);at+8<=pc;at+=4){
      uint32_t select=image.word(at),store=image.word(at+4);
      if((select&0xffe00c00)!=0x9a800000||((select>>12)&15)!=1)continue;
      unsigned result=select&31,yes=(select>>5)&31,no=(select>>16)&31;
      bool stored=(store&0xffe00c00)==0xf8000000&&(store&31)==result&&((store>>5)&31)==29;
      if(!stored&&(store&0xff800000)==0x92800000){
       uint32_t indexed=image.word(at+8);bool decoded=false;int64_t offset=instruction_immediate(store,&decoded);
       stored=decoded&&offset<0&&offset>=-65536&&(indexed&0xffe0fc00)==0xf8206800&&(indexed&31)==result&&((indexed>>5)&31)==29&&((indexed>>16)&31)==(store&31);
      }
      if(!stored)continue;
      bool true_value=false,false_value=false;
      for(uint64_t before=std::max(fn.value,at>16?at-16:0);before<at;before+=4){uint32_t add=image.word(before);
       if((add&0xffc003e0)!=0x910002c0)continue;
       unsigned reg=add&31,immediate=(add>>10)&4095;
       true_value|=reg==yes&&immediate==0x20;false_value|=reg==no&&immediate==0x30;
      }
      if(true_value&&false_value)guards.emplace_back(at,pc);
     }
    }
   }
  }
 };
 scan_range(0,functions.size());
 if(guards.empty()&&!has_cache){
  size_t before_private=functions.size();
  append_private_class_helpers(image,name,functions);
  scan_range(before_private,functions.size());
 }
 if(calls.empty())return false;
 if(guards.empty())return !has_cache;
 if(guards.size()!=1)return false;
 auto add=[&](uint64_t pc,uint32_t replacement){Patch patch{};patch.address=live+pc;patch.size=4;patch.group=2;memcpy(patch.original,image.at(pc,4),4);memcpy(patch.bytes,&replacement,4);patches.push_back(patch);};
 uint32_t select=image.word(guards.front().first);unsigned no=(select>>16)&31;
 add(guards.front().first,0xaa0003e0|(no<<16)|(select&31));add(guards.front().second,0xd503201f);
 diagnostic+=std::string(name)+": current boundary selected over flight bitmap cache; ";return true;
}

static bool decode_fp_access_at(const ElfImage&image,uint64_t pc,bool store,int expected_reg,unsigned&reg_out,int64_t&slot_out,uint64_t&len_out){
 if(!image.at(pc,4)||!image.executable(pc,4))return false;
 uint32_t w=image.word(pc);
 uint32_t near_op=store?0xf80003a0u:0xf84003a0u;
 uint32_t far_op=store?0xf8316ba0u:0xf8716ba0u;
 int64_t slot=0;unsigned reg=32;uint64_t len=0;
 if((w&0xffe00fe0)==near_op){
  bool decoded=false;slot=instruction_immediate(w,&decoded);
  if(!decoded||slot>-8||slot<-256||(slot%8)!=0)return false;
  reg=w&31;len=4;
 }else if(image.at(pc,8)&&image.executable(pc,8)&&(w&0xffe0001f)==0x92800011){
  uint32_t w1=image.word(pc+4);
  if((w1&0xffffffe0)!=far_op)return false;
  bool decoded=false;slot=instruction_immediate(w,&decoded);
  if(!decoded||slot>-8||slot<-65536||(slot%8)!=0)return false;
  reg=w1&31;len=8;
 }else return false;
 if(expected_reg>=0?reg!=unsigned(expected_reg):reg>=29)return false;
 reg_out=reg;slot_out=slot;len_out=len;return true;
}
static bool decode_fp_load_at(const ElfImage&image,uint64_t pc,int expected_reg,unsigned&reg_out,int64_t&slot_out,uint64_t&len_out){
 return decode_fp_access_at(image,pc,false,expected_reg,reg_out,slot_out,len_out);
}
static bool decode_fp_store_at(const ElfImage&image,uint64_t pc,int expected_reg,unsigned&reg_out,int64_t&slot_out,uint64_t&len_out){
 return decode_fp_access_at(image,pc,true,expected_reg,reg_out,slot_out,len_out);
}
static bool decode_fp_load_before(const ElfImage&image,uint64_t end_pc,int expected_reg,unsigned&reg_out,int64_t&slot_out,uint64_t&start_out){
 uint64_t len=0;
 if(end_pc>=4&&decode_fp_load_at(image,end_pc-4,expected_reg,reg_out,slot_out,len)&&len==4){start_out=end_pc-4;return true;}
 if(end_pc>=8&&decode_fp_load_at(image,end_pc-8,expected_reg,reg_out,slot_out,len)&&len==8){start_out=end_pc-8;return true;}
 return false;
}
static bool decode_frame_slot_anchor(const ElfImage&image,uint64_t pc,int64_t&slot){
 unsigned reg=0;uint64_t len=0;
 if(decode_fp_store_at(image,pc,-1,reg,slot,len)||decode_fp_load_at(image,pc,-1,reg,slot,len))return true;
 if(!image.at(pc,4)||!image.executable(pc,4)||(image.word(pc)&0xfc000000)!=0x94000000)return false;
 // Subform 2a: heroTag load immediately before ldur w1,[xReg,#7]; add x1,x1,x28,lsl #32; bl getByHeroTagPackageName.
 if(pc>=12&&image.at(pc-12,12)&&image.executable(pc-12,12)&&
    image.word(pc-4)==0x8b1c8021&&(image.word(pc-8)&0xfffffc1f)==0xb8407001){
  unsigned src=(image.word(pc-8)>>5)&31;uint64_t start=0;
  if(src<29&&decode_fp_load_before(image,pc-8,int(src),reg,slot,start))return true;
 }
 // Subform 2b: return-value spill after bl ShortcutIconGetxController.get.
 uint32_t value_regs=1u<<0;
 uint64_t q=pc+4;
 for(unsigned step=0;step<8&&value_regs;step++){
  if(!image.at(q,4)||!image.executable(q,4))break;
  uint32_t w=image.word(q);
  if((w&0xfc000000)==0x94000000||(w&0x7c000000)==0x14000000||(w&0xff000010)==0x54000000||
     (w&0x7e000000)==0x34000000||(w&0x7e000000)==0x36000000||(w&0xfe1ffc1f)==0xd61f0000||
     (w&0xfffffc1f)==0xd63f0000)break;
  if(decode_fp_store_at(image,q,-1,reg,slot,len)){
   if(value_regs&(1u<<reg))return true;
   if(len==8)value_regs&=~(1u<<17);
   q+=len;continue;
  }
  if((w&0xffe0ffe0)==0xaa0003e0){
   unsigned dst=w&31,src=(w>>16)&31;
   if(dst<31){
    if(src<31&&(value_regs&(1u<<src)))value_regs|=1u<<dst;
    else value_regs&=~(1u<<dst);
   }
   q+=4;continue;
  }
  Roles r=roles(w);if(!r.known)break;
  for(unsigned i=0;i<r.writes;i++)if(r.write[i].bank==0){
   unsigned wreg=(w>>r.write[i].shift)&31;
   if(wreg<31)value_regs&=~(1u<<wreg);
  }
  q+=4;
 }
 return false;
}

// Some launchers share controller lookup between precreation and window
// capture. Follow the successful non-null edge to the actual GlobalKey lookup.
// The old inline tag dispatch has no call site in this layout.
struct SharedCapture {
 uint64_t key_calls[2]{};
 unsigned models[2]{};
};
static bool shared_icon_lookup(const ElfImage&image,const Program&program,Resolved&out,SharedCapture&layout){
 auto lookup=image.named("SfAnimIconCapture.findIconController");
 auto get=image.named("ShortcutIconGetxController.tryGet");
 auto element=image.named("GlobalKey._currentElement");
 auto render=image.named("Element.findRenderObject");
 auto capture=image.named("RenderRepaintBoundary.toImage");
 if(lookup.size()!=1||get.size()!=1||element.size()!=1||render.size()!=1||capture.size()!=1||
    !named_widget_call(image,lookup.front(),"AllAppGridItem.getTagForAllApp")||
    direct_calls(image,lookup.front(),get.front().value).empty())return false;
 auto addresses=out.addresses;
 auto bind=[&](uint32_t source,uint64_t pc){
  for(size_t i=0;i<program.anchor_count;i++)if(program.anchors[i].source==source){
   if(addresses[i]&&addresses[i]!=pc)return false;
   addresses[i]=uint32_t(pc);return true;
  }
  return false;
 };
 for(bool window:{false,true}){
  const char*name=window?"SfWindowAnimImplementor.prepareIconLayers":"SfAnimIconCapture._buildLayersFromIconInfo";
  auto owners=image.named(name);
  if(owners.size()!=1)return false;
  append_class_helpers(image,name,owners);
  uint64_t call=0,end=0;
  for(const auto&fn:owners)for(auto pc:direct_calls(image,fn,lookup.front().value)){
   if(call)return false;
   call=pc;end=fn.value+fn.size;
  }
  unsigned reg;int64_t slot;uint64_t len;
  if(!call||!decode_fp_store_at(image,call+4,0,reg,slot,len))return false;
  uint64_t guard=call+8+len;
  if(image.word(guard-4)!=0x6b16001f)return false;
  uint32_t cond=image.word(guard)&0xff00001f;
  if(cond!=0x54000000&&cond!=0x54000001)return false;
  uint64_t target=branch_target(image.word(guard),guard);
  if(target<=guard||target>=end)return false;
  uint64_t pc=cond==0x54000001?target:guard+4;
  // The controller stays in x0. Accept either stack addressing form for
  // the icon info, or a context load followed by pointer decompression.
  if(!decode_fp_load_at(image,pc,-1,reg,slot,len)||!reg)return false;
  pc+=len;
  if((image.word(pc)&0xffe00fe0)==(0xb8400000|(reg<<5))){
   reg=image.word(pc)&31;
   if(!reg||image.word(pc+4)!=(0x8b1c8000|(reg<<5)|reg))return false;
   pc+=8;
  }
  if(reg!=1&&reg!=2)return false;
  layout.models[window]=reg;
  uint32_t type=image.word(pc);
  if((type&0xffffffe0)!=(0xf8417000|(reg<<5))||!(type&31)||(type&31)==reg||
     image.word(pc+4)!=(0xf100201f|((type&31)<<5)))return false;
  uint64_t gate=pc+8,key=gate+16;
  if(key+32>=end||(image.word(gate)&0xff00001f)!=0x54000001||
     branch_target(image.word(gate),gate)<=key+32||branch_target(image.word(gate),gate)>=end||
     (image.word(gate+4)&0xffe0001f)!=0xd2800011||image.word(gate+8)!=0xb8716801||
     image.word(gate+12)!=0x8b1c8021)return false;
  auto calls=[&](uint64_t at,uint64_t fn){return (image.word(at)&0xfc000000)==0x94000000&&branch_target(image.word(at),at)==fn;};
  if(!calls(key,element.front().value)||image.word(key+4)!=0x6b16001f||
     image.word(key+8)!=0x54000061||image.word(key+12)!=0xaa1603e3||
     image.word(key+16)!=0x14000004||image.word(key+20)!=0xaa0003e1||
     !calls(key+24,render.front().value)||image.word(key+28)!=0xaa0003e3||image.word(key+32)!=0xaa0303e0)return false;
  layout.key_calls[window]=key;
  if(!bind(window?0x1c89c1c:0x1b482a8,call)||!bind(window?0x1c89c3c:0x1b482c0,gate)||
     !bind(window?0x1c89c58:0x1b482dc,key+12)||!bind(window?0x1c89c60:0x1b482e4,key+20)||
     !bind(window?0x1c89c6c:0x1b482f0,key+32))return false;
  if(!window&&!bind(0x1b482c4,gate+4))return false;
  uint64_t raster=0;
  for(uint64_t q=key+32;q<branch_target(image.word(gate),gate);q+=4)if(calls(q,capture.front().value)){
   if(raster)return false;
   raster=q;
  }
  if(!raster||!bind(window?0x1c89e44:0x1b48494,raster+4))return false;
 }
 out.addresses.swap(addresses);
 out.diagnostic+="shared SF controller lookup; ";
 return true;
}

// A return needs the current boundary, even when the existing SF layers have
// the same source identity. Route that case through the stock release path.
static bool recapture_return_boundary(const ElfImage&image,uintptr_t live,std::vector<Patch>&patches){
 auto owners=image.named("SfWindowAnimImplementor.prepareIconLayers");
 auto reparent=image.named("RustLibApiImpl.crateApiRecentsSfAnimAgentSfAnimAgentReparentIconToHome");
 auto release=image.named("SfWindowAnimImplementor.releaseIconLayers");
 auto precreate=image.named("SfWindowAnimImplementor._tryReusePreCreated");
 auto log=image.named("_LoggerImpl.i");
 if(owners.size()!=1||reparent.size()!=1||release.size()!=1||precreate.size()!=1||log.size()!=1)return false;
 append_class_helpers(image,"SfWindowAnimImplementor.prepareIconLayers",owners);
 bool ambiguous=false;
 auto find_owner=[&](size_t begin)->const Symbol*{
  const Symbol*found=nullptr;
  for(size_t i=begin;i<owners.size();i++){
   const auto&fn=owners[i];
   if(direct_calls(image,fn,reparent.front().value).size()==1&&
      direct_calls(image,fn,precreate.front().value).size()==1){
    if(found){ambiguous=true;return nullptr;}
    found=&fn;
   }
  }
  return found;
 };
 const Symbol*matched=find_owner(0);
 if(!matched&&!ambiguous){
  size_t before_private=owners.size();
  append_private_class_helpers(image,"SfWindowAnimImplementor.prepareIconLayers",owners);
  matched=find_owner(before_private);
 }
 if(!matched||ambiguous)return false;
 const auto&owner=*matched;uint64_t end=image.symbol_end(owner);
 auto reparent_calls=direct_calls(image,owner,reparent.front().value);
 auto precreate_calls=direct_calls(image,owner,precreate.front().value);
 uint64_t reuse=reparent_calls.front(),pre=precreate_calls.front();
 if(reuse+24>=pre||pre+36>=end)return false;

 auto is_true_branch=[&](uint64_t pc){return (image.word(pc)&0xfff8001f)==0x37200000;};
 // Reparent is followed by the iterator loop, then the early-return block.
 unsigned reg=0;int64_t slot=0;uint64_t len=0;
 if(!decode_fp_load_at(image,reuse+4,2,reg,slot,len)||
    (image.word(reuse+4+len)&0xfc000000)!=0x14000000||
    branch_target(image.word(reuse+4+len),reuse+4+len)>=reuse)return false;

 uint64_t release_start=0,guard=0,guard_load_start=0,guard_load_len=0;
 int64_t receiver_slot=0;
 for(uint64_t call:direct_calls(image,owner,release.front().value)){
  uint64_t r_start=0;int64_t r_slot=0;
  if(call<=reuse||call+8>=pre||!decode_fp_load_before(image,call,1,reg,r_slot,r_start))continue;
  for(uint64_t pc=call+4;pc<pre;pc+=4){
   if(!is_true_branch(pc))continue;
   uint64_t next=branch_target(image.word(pc),pc);
   if(next<=pre||next>=end)continue;
   int64_t s1=0,s2=0;uint64_t l1=0,l2=0;
   if(!decode_fp_load_at(image,pc+4,1,reg,s1,l1)||s1!=r_slot||
      !decode_fp_load_at(image,pc+4+l1,2,reg,s2,l2)||pc+4+l1+l2!=pre)continue;
   uint64_t g_start=0;int64_t open_slot=0;
   if(!decode_fp_load_before(image,pc,0,reg,open_slot,g_start))continue;
   if(release_start)return false;
   release_start=r_start;receiver_slot=r_slot;guard=pc;
   guard_load_start=g_start;guard_load_len=pc-g_start;
  }
 }
 if(!release_start||guard_load_len<4||guard_load_len>8)return false;
 uint64_t entry=0;
 for(uint64_t pc=owner.value;pc+12<reuse;pc+=4){
  if(!is_true_branch(pc))continue;
  uint64_t exit=branch_target(image.word(pc),pc);
  if(exit<=reuse+16||exit+16>=release_start)continue;
  int64_t s1=0,s2=0;uint64_t l1=0,l2=0;
  if(!decode_fp_load_at(image,pc+4,1,reg,s1,l1)||s1!=receiver_slot||
     !decode_fp_load_at(image,pc+4+l1,-1,reg,s2,l2)||s2==receiver_slot)continue;
  if(entry)return false;
  entry=pc+4;
 }
 if(!entry)return false;
 uint64_t resume=0;
 for(uint64_t pc:direct_calls(image,owner,log.front().value)){
  int64_t s2=0;uint64_t l2=0;
  if(pc<entry+16||pc+8>=reuse||!decode_fp_load_at(image,pc+4,2,reg,s2,l2)||s2!=receiver_slot)continue;
  if(resume)return false;
  resume=pc+4;
 }
 size_t patch_words=size_t(guard_load_len/4)+2;
 uint32_t code[4]{};
 if(!resume||entry+patch_words*4>resume)return false;
 // Use the same opening flag as the press-cache guard. Only a closing
 // call leaves the reuse block. Opening resumes after its reuse log,
 // where the stock code reloads the receiver and runs the iterator.
 for(size_t i=0;i<guard_load_len/4;i++)code[i]=image.word(guard_load_start+i*4);
 if(!encode_relative(image.word(guard),entry+guard_load_len,release_start,3,code[guard_load_len/4])||
    !encode_relative(0x14000000,entry+guard_load_len+4,resume,1,code[guard_load_len/4+1]))return false;
 Patch patch{};patch.address=live+entry;patch.size=uint32_t(patch_words*4);patch.group=2;
 memcpy(patch.original,image.at(entry,patch.size),patch.size);
 memcpy(patch.bytes,code,patch.size);patches.push_back(patch);return true;
}

static bool decode_add_sp_imm(uint32_t w,uint32_t&rd,int64_t&imm){
 if((w&0xff8003e0)!=0x910003e0)return false;
 rd=w&31;
 if(rd==31)return false;
 uint32_t shift=(w>>22)&1;
 imm=int64_t((w>>10)&0xfff)<<(shift*12);
 return true;
}

static bool material_frame_info(const ElfImage&image){
 auto render=image.named("_ZNK8impeller15MiGlassContents6RenderERKNS_14ContentContextERKNS_6EntityERNS_10RenderPassE",true);
 auto bind=image.named("_ZN8impeller25MiGlassV13F16VertexShader13BindFrameInfoERNS_14ResourceBinderENS_10BufferViewE",true);
 auto upload=image.named("_ZN8impeller10HostBuffer7EmplaceEPKvmm",true);
 auto transform=image.named("_ZN8impeller6Entity18GetShaderTransformEfRKNS_10RenderPassERKNS_6MatrixE",true);
 if(render.size()!=1||bind.size()!=1||upload.size()!=1||transform.size()!=1)return false;
 const uint64_t start=render.front().value,end=image.symbol_end(render.front());
 auto calls=direct_calls(image,render.front(),bind.front().value);
 auto transforms=direct_calls(image,render.front(),transform.front().value);
 if(calls.size()!=2||transforms.size()!=2)return false;
 auto is_branch=[](uint32_t w){
  return (w&0x7c000000)==0x14000000||(w&0xff000010)==0x54000000||
         (w&0x7e000000)==0x34000000||(w&0x7e000000)==0x36000000;
 };
 int64_t frame_off=-1;
 for(uint64_t pc:calls){
  uint64_t emplace=0;
  for(uint64_t q=pc;q>start&&pc-q<=32;){
   q-=4;uint32_t w=image.word(q);
   if((w&0xfc000000)==0x94000000){
    if(branch_target(w,q)==upload.front().value)emplace=q;
    break;
   }
   if(is_branch(w))break;
  }
  if(!emplace)return false;
  bool size_ok=false,size_clobbered=false,ptr_ok=false,ptr_clobbered=false;
  int64_t local_off=-1;
  for(uint64_t q=emplace;q>start&&emplace-q<=48;){
   q-=4;uint32_t w=image.word(q);
   if(is_branch(w))break;
   if(!size_ok&&!size_clobbered){
    if((w&0x1f800000)==0x12800000&&(w&31)==3){
     bool decoded=false;int64_t size=instruction_immediate(w,&decoded);
     size_ok=decoded&&size==192;
     size_clobbered=true;
    }else{
     Roles r=roles(w);
     for(unsigned i=0;i<r.writes;i++)if(r.write[i].bank==0&&((w>>r.write[i].shift)&31)==3)size_clobbered=true;
    }
   }
   if(!ptr_ok&&!ptr_clobbered){
    uint32_t rd=0;int64_t imm=0;
    if(decode_add_sp_imm(w,rd,imm)&&rd==2){
     local_off=imm;ptr_ok=true;ptr_clobbered=true;
    }else{
     Roles r=roles(w);
     for(unsigned i=0;i<r.writes;i++)if(r.write[i].bank==0&&((w>>r.write[i].shift)&31)==2)ptr_clobbered=true;
    }
   }
   if(size_ok&&ptr_ok)break;
  }
  if(!size_ok||!ptr_ok||(frame_off>=0&&local_off!=frame_off))return false;
  frame_off=local_off;
 }
 if(frame_off<0)return false;
 // Collect callee-saved/local registers initialized to sp + frame_off.
 uint32_t frame_regs=0;
 for(uint64_t pc=start;pc+4<=end;pc+=4){
  uint32_t rd=0;int64_t imm=0;
  if(decode_add_sp_imm(image.word(pc),rd,imm)&&imm==frame_off)frame_regs|=1u<<rd;
 }
 // Each F16 path writes Entity::GetShaderTransform into FrameInfo+0x00 and
 // stores the 64-byte screen matrix into FrameInfo+0x40..+0x80.
 for(size_t idx=0;idx<2;idx++){
  const uint64_t gt=transforms[idx];
  if(gt>=calls[idx]||(idx==1&&gt<=calls[0]))return false;
  bool sret_ok=false;
  for(uint64_t q=gt;q>start&&gt-q<=64;){
   q-=4;uint32_t w=image.word(q);
   if(is_branch(w)||(w&0xfc000000)==0x94000000)break;
   uint32_t rd=0;int64_t imm=0;
   if(decode_add_sp_imm(w,rd,imm)&&rd==0){sret_ok=(imm==frame_off);break;}
   if((w&0xffe0ffff)==0xaa0003e0){sret_ok=(frame_regs&(1u<<((w>>16)&31)))!=0;break;}
   Roles r=roles(w);
   bool writes_x0=false;
   for(unsigned i=0;i<r.writes;i++)if(r.write[i].bank==0&&((w>>r.write[i].shift)&31)==0)writes_x0=true;
   if(writes_x0)break;
  }
  if(!sret_ok)return false;
  uint32_t live_regs=frame_regs,quads=0;
  for(uint64_t q=gt+4;q+4<=end&&q-gt<=96;q+=4){
   uint32_t w=image.word(q);
   if(is_branch(w)||(w&0xfc000000)==0x94000000||(w&0xfffffc1f)==0xd63f0000)break;
   auto mark_store=[&](uint32_t rn,int64_t raw_off,unsigned count){
    int64_t rel=0;
    if(rn==31)rel=raw_off-frame_off;
    else if(live_regs&(1u<<rn))rel=raw_off;
    else return;
    for(unsigned k=0;k<count;k++){
     int64_t pos=rel+int64_t(k)*16;
     if(pos>=0x40&&pos<0x80&&((pos-0x40)&15)==0)quads|=1u<<((pos-0x40)/16);
    }
   };
   if((w&0xffc00000)==0xad000000){
    // STP Qt1, Qt2, [Xn, #imm7*16]
    int32_t imm7=int32_t((w>>15)&0x7f);if(imm7&0x40)imm7-=0x80;
    mark_store((w>>5)&31,int64_t(imm7)*16,2);
   }else if((w&0xffc00000)==0x3d800000){
    // STR Qt, [Xn, #imm12*16]
    mark_store((w>>5)&31,int64_t((w>>10)&0xfff)*16,1);
   }else if((w&0xffe00c00)==0x3c800000){
    // STUR Qt, [Xn, #simm9]
    int32_t simm9=int32_t((w>>12)&0x1ff);if(simm9&0x100)simm9-=0x200;
    mark_store((w>>5)&31,simm9,1);
   }
   Roles r=roles(w);
   for(unsigned i=0;i<r.writes;i++)if(r.write[i].bank==0){
    uint32_t dst=(w>>r.write[i].shift)&31;
    if(dst<31)live_regs&=~(1u<<dst);
   }
   uint32_t rd=0;int64_t imm=0;
   if(decode_add_sp_imm(w,rd,imm)&&imm==frame_off)live_regs|=1u<<rd;
   if(quads==0xf)break;
  }
  if(quads!=0xf)return false;
 }
 return true;
}

static bool material_glass_cache(const ElfImage&image){
 auto get=image.named_with_scalar_tail("_ZN8impeller12MiGlassCache6TryGetERKNS_19MiGlassBlurCacheKeyERKNS_5TRectIfEEPNS0_14BlurCacheEntryEPb",3);
 auto tinted=image.named_with_scalar_tail("_ZN8impeller12MiGlassCache12TryGetTintedERKNS_19MiGlassBlurCacheKeyERKNS_17MiGlassTintConfigEjPNSt3_fl10shared_ptrINS_7TextureEEE",3);
 auto remove=image.named("_ZN8impeller12MiGlassCache6RemoveERKNS_19MiGlassBlurCacheKeyE");
 auto query=image.named("_ZN8impeller19MiGlassFilterHelper15QueryGlassCacheEPKN7flutter18DlGlassImageFilterERKNS_14ContentContextERKNS_5TRectIfEENSt3_fl8optionalImEERKNS_19MiGlassBlurCacheKeyERKNS_6MatrixEb",true);
 auto draw=image.named("_ZN8impeller6Canvas17DrawHyperMaterialEPKN7flutter13DlImageFilterERKNS_5TRectIfEERKNSt3_fl8optionalIS6_EENSA_IlEENSA_ImEEf");
 auto acquire=image.named("_ZN8impeller6Canvas24AcquireGlassBlurTexturesEPKN7flutter18DlGlassImageFilterERKNS_5TRectIfEENSt3_fl8optionalImEEfRNS_18MiGlassCacheResultEb");
 auto find=image.named("_ZNSt3_fl12__hash_tableINS_17__hash_value_typeIN8impeller19MiGlassBlurCacheKeyENS2_12MiGlassCache14BlurCacheEntryEEENS_22__unordered_map_hasherIS3_S6_NS4_16BlurCacheKeyHashENS_8equal_toIS3_EELb1EEENS_21__unordered_map_equalIS3_S6_SA_S8_Lb1EEENS_9allocatorIS6_EEE4findIS3_EENS_15__hash_iteratorIPNS_11__hash_nodeIS6_PvEEEERKT_");
 if(get.size()!=1||tinted.size()!=1||remove.size()!=1||query.size()!=1||draw.size()!=1||acquire.size()!=1||find.size()!=1)return false;
 if(direct_calls(image,draw.front(),get.front().value).empty()||
    direct_calls(image,draw.front(),tinted.front().value).size()!=1||
    direct_calls(image,acquire.front(),query.front().value).empty()||
    direct_calls(image,query.front(),get.front().value).size()!=1||
    direct_calls(image,query.front(),remove.front().value).empty()||
    direct_calls(image,remove.front(),find.front().value).empty())return false;
 auto lookups=direct_calls(image,get.front(),find.front().value);
 if(lookups.size()!=1)return false;

 // The hash table reads the five key fields through x2. Register
 // destinations and load ordering can vary without changing the layout.
 bool mode=false,backdrop=false,pass_blur=false,radii=false;
 const auto&lookup=find.front();
 for(uint64_t pc=lookup.value,end=pc+std::min<uint64_t>(lookup.size,24*4);pc+4<=end;pc+=4){
  uint32_t word=image.word(pc),opcode=word&0xffc003e0;
  int64_t offset=instruction_immediate(word);
  mode|=opcode==0xb9800040&&offset==0;
  backdrop|=opcode==0xf9400040&&offset==8;
  pass_blur|=opcode==0x39400040&&offset==0x10;
  radii|=opcode==0x69400040&&offset==0x14;
 }
 if(!mode||!backdrop||!pass_blur||!radii)return false;

 // TryGet clears its optional bool before looking up the key. Accept an
 // x4 alias and intervening instructions between the null check and store.
 uint32_t out_registers=1u<<4;
 uint64_t null_exit=0;
 for(uint64_t pc=get.front().value,end=std::min(lookups.front(),pc+24*4);pc<end;pc+=4){
  uint32_t word=image.word(pc);
  if((word&0xffe0ffe0)==0xaa0003e0&&(out_registers&(1u<<((word>>16)&31))))
   out_registers|=1u<<(word&31);
  if((word&0xff000000)==0xb4000000&&(out_registers&(1u<<(word&31))))
   null_exit=branch_target(word,pc);
  if((word&0xfffffc1f)==0x3900001f&&(out_registers&(1u<<((word>>5)&31)))&&pc<null_exit&&null_exit<=end)
   return true;
 }
 return false;
}

static bool capture_layer_hash_abi(const ElfImage&image){
 auto hashes=image.named("_getHash");
 if(hashes.size()!=1)return false;
 // The native bridge invokes this Dart leaf with x15 and x26 prepared.
 // Verify the entire leaf, including the in-object atomic hash update, so
 // there can be no call or safepoint on the temporary native stack.
 const uint32_t leaf[]={
  0xf94001e0,0xb8403000,0xb4000060,0xd37ff800,0xd65f03c0,
  0xf9445b41,0x92407c22,0xd360fc23,0xd29b4c21,0xf2bfffe1,
  0x9b027c21,0x8b030021,0xf9045b41,0x92407421,0xb4fffee1,
  0xf94001e0,0xd1000400,0xd3607c23,0xc85f7c02,0xd360fc44,
  0xb50000c4,0xaa030042,0xc8047c02,0xb5ffff64,0xd37ff820,
  0xd65f03c0,0xd5033f5f,0xd37ff880,0xd65f03c0,
 };
 const auto*code=image.at(hashes.front().value,sizeof(leaf));
 return code&&image.symbol_end(hashes.front())>=hashes.front().value+sizeof(leaf)&&
        !memcmp(code,leaf,sizeof(leaf));
}

static bool plan_material_scroll(const ElfImage&image,uintptr_t live,uintptr_t adapter,std::vector<Patch>&patches){
 auto workspace=image.named("WorkspaceGetxController._folderClingController");
 auto scrolling=image.named("MamlVisibilitySignals.setScrolling");
 auto set_value=image.named("RxObjectMixin.value=");
 auto position=image.named("_PagePosition.page");
 if(scrolling.size()!=1||set_value.empty())return false;
 const uint64_t entry=scrolling.front().value;
 auto refresh=image.named("WorkspaceGetxController.refreshPageTransition");
 uint64_t call=0;
 if(!refresh.empty()){
  auto state=image.named("WorkspaceGetxController.isPageInTransition");
  refresh.erase(std::remove_if(refresh.begin(),refresh.end(),[&](const Symbol&fn){
   return direct_calls(image,fn,entry).empty();
  }),refresh.end());
  if(refresh.size()!=1||state.size()!=1||!dart_frame(image,refresh.front()))return false;
  auto reads=direct_calls(image,refresh.front(),state.front().value);
  auto writes=direct_calls(image,refresh.front(),entry);
  if(reads.size()!=1||writes.size()!=1||reads.front()+12!=writes.front())return false;
  call=writes.front();
  // The returned bool goes straight to x2, with the signal receiver
  // reloaded from the slot in which it was saved before the getter.
  unsigned reg;int64_t slot,saved;uint64_t len;
  if(!decode_fp_store_at(image,call-16,0,reg,saved,len)||len!=4||
     !decode_fp_load_at(image,call-8,1,reg,slot,len)||len!=4||slot!=saved||
     image.word(call-4)!=0xaa0003e2)return false;
 }else{
  if(workspace.size()!=1||position.size()!=1)return false;
  // The compiler emits the anonymous page listener in the gap after this
  // named getter. Qualify the listener using its page-position call.
  auto listener=workspace.front();
  const uint64_t end=image.symbol_end(listener);
  listener.value+=listener.size;
  if(listener.value>=end||image.word(listener.value)!=0xa9bf79fd)return false;
  listener.size=end-listener.value;
  auto calls=direct_calls(image,listener,scrolling.front().value);
  auto page_calls=direct_calls(image,listener,position.front().value);
  if(calls.size()!=1||page_calls.empty()||page_calls.front()>=calls.front())return false;
  call=calls.front();
  // The workspace selects a canonical bool from the page-position
  // comparison, spills it, and reloads the same value in argument x2.
  if(call<listener.value+56||image.word(call-56)!=0x910082d0||
     image.word(call-52)!=0x9100c2d1||image.word(call-48)!=0x9a91c202||
     image.word(call-44)!=0xf81f03a2||image.word(call-4)!=0xf85f03a2)return false;
 }
 const uint32_t setter=image.word(entry+84);
 const bool sets_value=(setter&0xfc000000)==0x94000000&&
  std::any_of(set_value.begin(),set_value.end(),[&](const Symbol&symbol){
   return symbol.value==branch_target(setter,entry+84);
  });
 return sets_value&&image.word(entry+20)==0xf81e83a2&&
        image.word(entry+48)==0xf85e83a0&&image.word(entry+80)==0xaa0003e2&&
        image.word(entry+88)==0xf85e83a0&&
        (image.word(entry+92)&0xfff8001f)==0x36200000&&
        add_widget_branch(image,live,call,adapter,2,true,patches);
}

static bool plan_material_scene(const ElfImage&image,uintptr_t live,uintptr_t adapter,std::vector<Patch>&patches){
 auto detector=image.named("SceneTransitionDetector.detectSceneTransition");
 auto sender=image.named("SceneAnimationSignalManager.sendSignal");
 auto processor=image.named("SceneAnimationSignalManager._processSignal");
 auto names=image.named("SceneAnimationSignalType._enumToString");
 if(detector.size()!=1||sender.size()!=1||processor.size()!=1||names.size()!=1)return false;
 auto calls=direct_calls(image,detector.front(),sender.front().value);
 if(calls.size()!=1)return false;
 const auto start=detector.front().value,call=calls.front();
 // The detector moves the animation signal from x3 to the sender's x2.
 if(call!=start+44||image.word(start+8)!=0xaa0303f0||
    image.word(start+12)!=0xaa0203e3||image.word(start+16)!=0xaa1003e2||
    image.word(call-4)!=0xaa0003e1)return false;
 auto process_calls=direct_calls(image,sender.front(),processor.front().value);
 const auto send=sender.front().value,process=processor.front().value;
 // The sender forwards x2. The processor loads signal.type before
 // interpolating the enum's name.
 if(process_calls.size()!=1||image.word(send+16)!=0xf81f03a2||
    image.word(process+12)!=0xf81a83a2||image.word(process+0x50)!=0xf85a83a5||
    image.word(process+0x54)!=0xb84070a6||image.word(process+0x58)!=0x8b1c80c6||
    image.word(process_calls.front()-16)!=0xb840f002||
    image.word(process_calls.front()-12)!=0x8b1c8042)return false;
 // Check the compressed enum-name load used by the original interpolation.
 unsigned name_loads=0;
 const auto&name=names.front();
 for(uint64_t pc=name.value;pc+12<=image.symbol_end(name);pc+=4)
  if(image.word(pc)==0xb840f022&&image.word(pc+4)==0x8b1c8042&&image.word(pc+8)==0xb8013002)
   ++name_loads;
 return name_loads==1&&add_widget_branch(image,live,call,adapter,2,true,patches);
}

static bool plan_maml_repaint(const ElfImage&image,uintptr_t live,uintptr_t adapter,Resolved&out,const SharedCapture*shared){
 auto keys=image.named("MamlIconCache.getGlobalKeyForTag");
 auto elements=image.named("GlobalKey._currentElement");
 auto hashes=image.named("_getHash");
 auto lengths=image.named("_HashVMBase._usedData");
 auto iterators=image.named("_CompactIterator.moveNext");
 auto strings=image.named("allocateOneByteString");
 auto controllers=image.named("ShortcutIconGetxController.get");
 auto render_objects=image.named("Element.findRenderObject");
 if(keys.size()!=1||elements.size()!=1||hashes.size()!=1||lengths.size()!=1||
    iterators.size()!=1||strings.size()!=1||(!shared&&controllers.size()!=1)||render_objects.size()!=1)return false;

 const uint64_t key=keys.front().value,element=elements.front().value;
 const uint64_t hash=hashes.front().value,length=lengths.front().value,iterator=iterators.front().value;
 const uint64_t string=strings.front().value;
 // Both registries use the current isolate field table. The element
 // lookup binds BuildOwner's map, then checks the compact map's data sentinel.
 uint32_t table=image.word(key+0x14),tags=image.word(key+0x18),binding=image.word(element+0x14);
 uint32_t owner=image.word(element+0x20),registry=image.word(element+0x34);
 if((table&0xffc003ff)!=0xf9400340||table!=image.word(element+0x10)||
    (tags&0xffc003ff)!=0xf9400000||(binding&0xffc003ff)!=0xf9400000||
    image.word(key+0x1c)!=0xf9402370||image.word(key+0x20)!=0x6b10001f||
    (owner&0xffe0001f)!=0xd2800011||image.word(element+0x24)!=0xb8716801||
    image.word(element+0x28)!=0x8b1c8021||(registry&0xffe00fff)!=0xb8400020||
    image.word(element+0x38)!=0x8b1c8000||image.word(element+0x3c)!=0xaa0003e1||
    image.word(element+0x4c)!=0xb840f022||image.word(element+0x54)!=0x6b00005f)return false;
 if(!named_widget_call(image,keys.front(),"_LinkedHashMapMixin.putIfAbsent")){
  // The VM emits several generic instantiations, so qualify the actual BL.
  uint32_t call=image.word(key+0x54);
  auto implementations=image.named("_LinkedHashMapMixin.putIfAbsent");
  if((call&0xfc000000)!=0x94000000||std::none_of(implementations.begin(),implementations.end(),[&](const Symbol&s){
   return s.value==branch_target(call,key+0x54);
  }))return false;
 }
 uint32_t lookup=image.word(element+0x44);
 auto lookups=image.named("_LinkedHashMapMixin._getValueOrData");
 if((lookup&0xfc000000)!=0x94000000||std::none_of(lookups.begin(),lookups.end(),[&](const Symbol&s){
  return s.value==branch_target(lookup,element+0x44);
 }))return false;

 // Corroborate the model identity hash, compact-map cursor and string
 // layout through the running ELF's own VM stubs.
 if(image.word(hash)!=0xf94001e0||image.word(hash+4)!=0xb8403000||image.word(hash+12)!=0xd37ff800||
    image.word(length)!=0xf94001e1||image.word(length+4)!=0xb8413020||
    image.word(iterator+0x64)!=0xb840b066||image.word(iterator+0x68)!=0x93417cc7||
    image.word(iterator+0x90)!=0x8b080870||image.word(iterator+0x94)!=0xb840f200||
    image.word(iterator+0x98)!=0x8b1c8000||image.word(iterator+0x9c)!=0x6b03001f)return false;
 uint32_t first=image.word(string+0x58),second=image.word(string+0x5c);
 if((first&0xffe0001f)!=0xd2800010||(second&0xffe0001f)!=0xf2a00010||
    image.word(string+0x60)!=0xaa100042||image.word(string+0x64)!=0xf81ff002||
    image.word(string+0x6c)!=0xb8007006)return false;
 uint32_t tag=uint32_t(instruction_immediate(first))|uint32_t(instruction_immediate(second));
 if((tag&0xfff)!=0x5c||tag>>12==0)return false;

 std::vector<Patch> patches;
 if(shared){
  for(auto key_call:shared->key_calls)
   if(!add_widget_branch(image,live,key_call-4,adapter+8,2,true,patches))return false;
 }else for(const char*name:{"SfAnimIconCapture._buildLayersFromIconInfo","SfWindowAnimImplementor.prepareIconLayers"}){
  auto functions=image.named(name);
  if(functions.size()!=1)return false;
  append_class_helpers(image,name,functions);
  size_t count=0;
  auto scan_range=[&](size_t begin,size_t finish)->bool{
   for(size_t i=begin;i<finish;i++){
    const auto&function=functions[i];
    auto controller_calls=direct_calls(image,function,controllers.front().value);
    auto key_calls=direct_calls(image,function,element);
    for(uint64_t call:key_calls){
     uint32_t load_model=image.word(call-24),load_key=image.word(call-8);
     unsigned model_reg=(load_model>>5)&31;
     if((model_reg!=0&&model_reg!=2)||(load_model&~0x3e0u)!=0xf8417001||
        image.word(call-20)!=0xf100203f||(image.word(call-16)&0xff00001f)!=0x54000001||
        (image.word(call-12)&0xffe0001f)!=0xd2800011||
        load_key!=(0xb8716801|((model_reg^2u)<<5))||image.word(call-4)!=0x8b1c8021||
        image.word(call+4)!=0x6b16001f||image.word(call+8)!=0x54000061||
        image.word(call+20)!=0xaa0003e1||(image.word(call+24)&0xfc000000)!=0x94000000||
        branch_target(image.word(call+24),call+24)!=render_objects.front().value||
        std::none_of(controller_calls.begin(),controller_calls.end(),[&](uint64_t pc){return pc<call-24&&call-pc<=64;}))
      continue;
     if(!add_widget_branch(image,live,call-4,adapter+(model_reg?8:0),2,true,patches))return false;
     count++;
    }
   }
   return true;
  };
  if(!scan_range(0,functions.size()))return false;
  if(count==0){
   size_t before_private=functions.size();
   append_private_class_helpers(image,name,functions);
   if(!scan_range(before_private,functions.size()))return false;
  }
  if(count!=1)return false;
 }
 out.maml_repaint={uint32_t(instruction_immediate(table)),uint32_t(instruction_immediate(tags)),
                   uint32_t(instruction_immediate(binding)),uint32_t(instruction_immediate(owner)),
                   uint32_t(instruction_immediate(registry)),tag>>12};
 out.patches.insert(out.patches.end(),patches.begin(),patches.end());
 return true;
}

// Folder previews key their capture boundary with GlobalObjectKey(controller),
// which compares by value and stays distinct from the controller's own key.
// MaterialApp allocates the class through its stub: a 16-byte instance in the
// GlobalKey class range from Element.mount, filled by the shared typed
// allocator whose fast path bumps the thread's top pointer. hashCode reads
// the value field. Any mismatch leaves previews keyless.
static void plan_preview_key(const ElfImage&image,uint64_t low,uint32_t span,IconRetakeLayout&layout){
 auto hashes=image.named("GlobalObjectKey.hashCode");
 auto identities=image.named("identityHashCode");
 auto apps=image.named("_MaterialAppState._buildWidgetApp");
 if(hashes.size()!=1||identities.empty()||apps.size()!=1)return;
 // hashCode returns identityHashCode(value).
 unsigned identity_calls=0;
 for(const auto&identity:identities)identity_calls+=unsigned(direct_calls(image,hashes.front(),identity.value).size());
 if(identity_calls!=1)return;
 uint32_t value=0;
 for(uint64_t pc=hashes.front().value;pc+12<=hashes.front().value+hashes.front().size;pc+=4){
  uint32_t load=image.word(pc);
  if((load&0xffe00fff)!=0xb8400001||image.word(pc+4)!=0x8b1c8021)continue;
  value=uint32_t(instruction_immediate(load));break;
 }
 uint64_t header=0;uint32_t top=0;unsigned stubs=0;
 const auto&app=apps.front();
 for(uint64_t pc=app.value;pc+4<=app.value+app.size;pc+=4){
  uint32_t call=image.word(pc);
  if((call&0xfc000000)!=0x94000000)continue;
  const uint64_t stub=branch_target(call,pc);
  if(!image.executable(stub,12))continue;
  uint32_t low_half=image.word(stub),high_half=image.word(stub+4),tail=image.word(stub+8);
  if((low_half&0xffe0001f)!=0xd2800002||(high_half&0xffe0001f)!=0xf2a00002||(tail&0xfc000000)!=0x14000000)continue;
  const uint64_t candidate=((low_half>>5)&0xffff)|(uint64_t((high_half>>5)&0xffff)<<16);
  const uint64_t cid=candidate>>12;
  if(cid<low||cid>low+span||(candidate&0xff)!=0x1c||((candidate>>8)&15)!=1)continue;
  const uint64_t allocator=branch_target(tail,stub+8);
  if(!image.executable(allocator,12)||image.word(allocator)!=0xd3482c44||image.word(allocator+4)!=0xd37cec84||
     (image.word(allocator+8)&0xffc07fff)!=0xa9401740)continue;
  const uint32_t offset=((image.word(allocator+8)>>15)&127)*8;
  if(stubs&&(candidate!=header||offset!=top))return;
  header=candidate;top=offset;stubs++;
 }
 // A 16-byte instance holds the type arguments and the value.
 if(!stubs||value!=0xb||!top)return;
 layout.preview_header=header;layout.preview_value=value;layout.allocation_top=top;
}

// A Hero flight inflates the icon's keyed capture boundary again in its
// overlay shuttle and in MultiFlyUnderlay. GlobalKey reparenting would then
// detach the boundary from the attached icon or from the visible copy. Guard
// the parent spill in _retakeInactiveElement, after the original lookup and
// Widget.canUpdate check, and derive every Dart field the guard reads.
static bool plan_icon_retake(const ElfImage&image,uintptr_t live,uintptr_t adapter,uintptr_t registration_adapter,Resolved&out,const SharedCapture*shared){
 auto retakes=image.named("Element._retakeInactiveElement");
 auto elements=image.named("GlobalKey._currentElement");
 auto updates=image.named("Widget.canUpdate");
 auto widgets=image.named("Element.widget");
 auto stateless=image.named("StatelessElement.build");
 auto desktop=image.named("ShortcutIconWidget.buildDesktopIcon");
 auto icon_build=image.named("ShortcutIconWidget.build");
 auto capture=image.named("SfAnimIconCapture._buildLayersFromIconInfo");
 auto controllers=image.named("ShortcutIconGetxController.get");
 if(retakes.size()!=1||elements.size()!=1||updates.size()!=1||widgets.size()!=1||stateless.size()!=1||
    desktop.size()!=1||icon_build.size()!=1||capture.size()!=1||(!shared&&controllers.size()!=1))return false;
 const auto&retake=retakes.front();
 if(!dart_frame(image,retake)||(image.word(retake.value+8)&0xffc003ff)!=0xd10001ef)return false;
 // (this, key, newWidget) arrive in x1..x3. The prologue spills this at
 // FP-8 and newWidget at FP-0x10 before looking up the key's element.
 const uint32_t shuffle[]={0xaa0203e0,0xaa0303f0,0xaa0203e3,0xaa1003e2,0xaa0103f0,0xaa0303e1,0xaa1003e3,0xf81f83a3,0xf81f03a2};
 for(size_t i=0;i<sizeof(shuffle)/sizeof(shuffle[0]);i++)if(image.word(retake.value+12+4*i)!=shuffle[i])return false;
 auto lookups=direct_calls(image,retake,elements.front().value);
 auto compares=direct_calls(image,retake,updates.front().value);
 const uint64_t lookup=retake.value+12+4*9;
 // A missing element returns null through the function's own epilogue.
 if(lookups.size()!=1||lookups.front()!=lookup||compares.size()!=1||
    image.word(lookup+4)!=0xaa0003e2||image.word(lookup+8)!=0xf81e83a2||image.word(lookup+12)!=0x6b16005f||
    (image.word(lookup+16)&0xff00001f)!=0x54000001||image.word(lookup+20)!=0xaa1603e0||
    image.word(lookup+24)!=0xaa1d03ef||image.word(lookup+28)!=0xa8c179fd||image.word(lookup+32)!=0xd65f03c0)return false;
 uint64_t site=0;uint32_t parent=0;
 for(uint64_t pc=compares.front()+4;pc+12<=retake.value+retake.size;pc+=4){
  uint32_t load=image.word(pc);
  if(image.word(pc-4)!=0xf85e83a3||(load&0xffe00fff)!=0xb8400064||image.word(pc+4)!=0x8b1c8084||
     image.word(pc+8)!=0xf81f03a4||image.word(pc+12)!=0x6b16009f||(image.word(pc+16)&0xff00001f)!=0x54000000)continue;
  if(site)return false;
  site=pc+8;parent=uint32_t(instruction_immediate(load));
 }
 if(!site)return false;

 // Element.widget is a leaf load of Element._widget with a null check.
 const uint64_t getter=widgets.front().value;
 uint32_t widget=image.word(getter);
 if((widget&0xffe00fff)!=0xb8400020||image.word(getter+4)!=0x8b1c8000||image.word(getter+8)!=0x6b16001f)return false;
 // Widget.canUpdate compares the receiver and argument keys at one offset.
 uint32_t key=0;
 for(uint64_t pc=updates.front().value;pc+20<=updates.front().value+updates.front().size;pc+=4){
  uint32_t first=image.word(pc+8),second=image.word(pc+16);
  if(image.word(pc)!=0xf85f83a1||image.word(pc+4)!=0xf85f03a0||(first&0xffe00fff)!=0xb8400022||
     image.word(pc+12)!=0x8b1c8042||(second&0xffe00fff)!=0xb8400001||
     instruction_immediate(first)!=instruction_immediate(second))continue;
  key=uint32_t(instruction_immediate(first));break;
 }
 // buildDesktopIcon loads the late controller and compares it with the
 // uninitialized-late sentinel from the object pool.
 uint32_t controller=0,sentinel=0;
 for(uint64_t pc=desktop.front().value+16;pc+16<=desktop.front().value+std::min<uint64_t>(desktop.front().size,64);pc+=4){
  uint32_t load=image.word(pc),pool=image.word(pc+8);
  // x2 holds the receiver, copied from x1 just before this load.
  if((image.word(pc-4)!=0xaa0103e2&&image.word(pc-8)!=0xaa0103e2)||(load&0xffe00fff)!=0xb8400040||
     image.word(pc+4)!=0x8b1c8000||(pool&0xffc003ff)!=0xf9400370||image.word(pc+12)!=0x6b10001f)continue;
  controller=uint32_t(instruction_immediate(load));sentinel=uint32_t(instruction_immediate(pool));break;
 }
 // The capture reads controller.captureKey before GlobalKey._currentElement.
 uint32_t capture_key=0;unsigned captures=0;
 append_class_helpers(image,"SfAnimIconCapture._buildLayersFromIconInfo",capture);
 auto scan_captures=[&](size_t begin,size_t finish){
  for(size_t i=begin;i<finish;i++){
   const auto&fn=capture[i];
   auto controller_calls=direct_calls(image,fn,controllers.front().value);
   for(uint64_t call:direct_calls(image,fn,elements.front().value)){
    uint32_t value=image.word(call-12),read=image.word(call-8);
    if((value&0xffe0001f)!=0xd2800011||(read&0xfffffc1f)!=0xb8716801||image.word(call-4)!=0x8b1c8021||
       std::none_of(controller_calls.begin(),controller_calls.end(),[&](uint64_t pc){return pc<call&&call-pc<=64;}))continue;
    capture_key=uint32_t(instruction_immediate(value));captures++;
   }
  }
 };
 if(shared){
  capture_key=uint32_t(instruction_immediate(image.word(shared->key_calls[0]-12)));
  captures=1;
 }else scan_captures(0,capture.size());
 if(captures==0){
  size_t before_private=capture.size();
  append_private_class_helpers(image,"SfAnimIconCapture._buildLayersFromIconInfo",capture);
  scan_captures(before_private,capture.size());
 }
 // StatelessElement.build calls widget.build through the dispatch table.
 uint32_t selector=0;unsigned dispatches=0;
 for(uint64_t pc=stateless.front().value+8;pc+12<=stateless.front().value+stateless.front().size;pc+=4){
  uint32_t low=image.word(pc-8),high=image.word(pc-4);
  if((low&0xffe0001f)!=0xd2800011||(high&0xffe0001f)!=0xf2a00011||image.word(pc)!=0x8b11001e||
     image.word(pc+4)!=0xf87e7abe||image.word(pc+8)!=0xd63f03c0)continue;
  selector=uint32_t(instruction_immediate(low)|instruction_immediate(high));dispatches++;
 }
 if(!parent||!widget||!key||!controller||!sentinel||captures!=1||!capture_key||dispatches!=1||!selector)return false;

 // Element.mount inlines the GlobalKey class-range test before registering
 // owner.registry[key] = this. A flight copy must not replace the attached
 // icon's registration, whose later unmount would then drop the key.
 auto mounts=image.named("Element.mount");
 if(mounts.size()!=1||!dart_frame(image,mounts.front())||image.word(mounts.front().value+20)!=0xf81f83a1)return false;
 uint64_t range=0,register_call=0;uint32_t owner_field=0;
 for(uint64_t pc=mounts.front().value+24;pc+44<=mounts.front().value+mounts.front().size;pc+=4){
  uint32_t load=image.word(pc),owner=image.word(pc+40);
  if((load&0xffe00fff)!=0xb8400002||uint32_t(instruction_immediate(load))!=key||image.word(pc+4)!=0x8b1c8042||
     image.word(pc+8)!=0xf85ff040||image.word(pc+12)!=0xd34c7c00||(image.word(pc+16)&0xffe0001f)!=0x92800011||
     image.word(pc+20)!=0x8b110010||(image.word(pc+24)&0xffc003ff)!=0xf100021f||image.word(pc+28)!=(0x54000008|((0x20/4)<<5))||
     image.word(pc+32)!=0xf85f83a0||(image.word(pc+36)&0xffe00fff)!=0xb8400001||owner!=0x8b1c8021||
     image.word(pc+44)!=0x6b16003f||(image.word(pc+48)&0xff00001f)!=0x54000000||image.word(pc+52)!=0xaa0003e3||
     (image.word(pc+56)&0xfc000000)!=0x94000000)continue;
  if(range)return false;
  range=pc+28;register_call=pc+56;owner_field=uint32_t(instruction_immediate(image.word(pc+36)));
 }
 if(!range||!owner_field)return false;
 // The registration body stores into BuildOwner's GlobalKey registry, the
 // same map that GlobalKey._currentElement reads.
 const uint64_t registration=branch_target(image.word(register_call),register_call);
 uint32_t registry=image.word(registration+8);
 if(!image.executable(registration,40)||image.word(registration)!=0xa9bf79fd||image.word(registration+4)!=0xaa0f03fd||
    (registry&0xffe00fff)!=0xb8400020||uint32_t(instruction_immediate(registry))!=out.maml_repaint.element_map||
    image.word(registration+12)!=0x8b1c8000||image.word(registration+16)!=0xaa0003e1||
    (image.word(registration+20)&0xfc000000)!=0x94000000||image.word(registration+24)!=0xaa1603e0||
    image.word(registration+28)!=0xaa1d03ef||image.word(registration+32)!=0xa8c179fd||image.word(registration+36)!=0xd65f03c0)return false;

 std::vector<Patch> patches;
 if(!add_widget_branch(image,live,site,adapter,2,true,patches)||
    !add_widget_branch(image,live,range,registration_adapter,2,true,patches))return false;
 out.icon_retake={parent,uint32_t(instruction_immediate(widget)),key,controller,sentinel,capture_key,selector,
                  live+uintptr_t(icon_build.front().value),owner_field};
 plan_preview_key(image,uint64_t(-instruction_immediate(image.word(range-12))),(image.word(range-4)>>10)&4095,out.icon_retake);
 out.patches.insert(out.patches.end(),patches.begin(),patches.end());
 return true;
}

// OverlayTrackerLayer::Paint paints its children only while the shared
// LayerState marks them visible; Preroll gates PrerollChildren the same way
// and stores the result as the layer's paint bounds.
static bool locate_overlay_tracker(const ElfImage&image,uintptr_t live,Resolved::OverlayTrackerLayout&out){
 auto unique=[&](const char*name)->Symbol{auto s=image.named(name);return s.size()==1&&image.executable(s.front().value,8)?s.front():Symbol{};};
 const Symbol paint=unique("_ZNK7flutter19OverlayTrackerLayer5PaintERNS_12PaintContextE");
 const Symbol preroll=unique("_ZN7flutter19OverlayTrackerLayer7PrerollEPNS_14PrerollContextE");
 const Symbol children=unique("_ZN7flutter14ContainerLayer15PrerollChildrenEPNS_14PrerollContextEPN8impeller5TRectIfEE");
 if(!paint.value||!preroll.value||!children.value)return false;
 uint32_t state_offset=0,visible_offset=0;
 unsigned state_reg=32,vis_reg=32,vtbl_reg=32,fn_reg=32;
 bool tested=false,dispatched=false;
 const uint64_t paint_end=std::min<uint64_t>(image.symbol_end(paint),paint.value+64);
 for(uint64_t pc=paint.value;pc+4<=paint_end;pc+=4){
  uint32_t w=image.word(pc);
  if(!tested&&(w&0xffc003e0)==0xf9400000){
   uint32_t off=uint32_t(((w>>10)&0xfff)*8);
   if(off>0){state_offset=off;state_reg=w&31;continue;}
  }
  if(!tested&&state_reg<32&&(w&0xffc00000)==0x39400000&&((w>>5)&31)==state_reg){
   visible_offset=(w>>10)&0xfff;vis_reg=w&31;continue;
  }
  if(!tested&&vis_reg<32){
   if(((w&0xff00001f)==0x54000001)||((w&0x7f000000)==0x34000000&&(w&31)==vis_reg)||((w&0x7ff80000)==0x36000000&&(w&31)==vis_reg)){tested=true;continue;}
  }
  if(tested&&(w&0xffffffe0)==0xf9400000){vtbl_reg=w&31;continue;}
  if(tested&&vtbl_reg<32&&(w&0xffc00000)==0xf9400000&&((w>>5)&31)==vtbl_reg&&((w>>10)&0xfff)>0){fn_reg=w&31;continue;}
  if(tested&&fn_reg<32&&(w&0xfffffc1f)==0xd61f0000&&((w>>5)&31)==fn_reg){dispatched=true;break;}
 }
 if(!state_offset||!tested||!dispatched)return false;
 // The single call to PrerollChildren follows the same visibility test.
 auto calls=direct_calls(image,preroll,children.value);
 if(calls.size()!=1)return false;
 const uint64_t call=calls.front(),preroll_end=image.symbol_end(preroll);
 if(call<preroll.value+20||!image.executable(call,16))return false;
 unsigned this_reg=32;
 for(uint64_t pc=call;pc>preroll.value&&call-pc<=32;){
  pc-=4;uint32_t w=image.word(pc);
  if((w&0xffe0ffff)==0xaa0003e0){this_reg=(w>>16)&31;break;}
 }
 if(this_reg<19||this_reg>28)return false;
 bool saw_state=false,saw_vis=false,saw_guard=false;
 unsigned p_state=32,p_vis=32;
 const uint64_t scan_begin=call>preroll.value+64?call-64:preroll.value;
 for(uint64_t pc=scan_begin;pc<call;pc+=4){
  uint32_t w=image.word(pc);
  if((w&0xfc000000)==0x94000000){saw_state=saw_vis=saw_guard=false;p_state=p_vis=32;continue;}
  if((w&0xffc00000)==0xf9400000&&((w>>5)&31)==this_reg&&uint32_t(((w>>10)&0xfff)*8)==state_offset){
   saw_state=true;p_state=w&31;continue;
  }
  if(saw_state&&(w&0xffc00000)==0x39400000&&((w>>5)&31)==p_state&&((w>>10)&0xfff)==visible_offset){
   saw_vis=true;p_vis=w&31;continue;
  }
  if(saw_vis&&(((w&0x7ff80000)==0x36000000&&(w&31)==p_vis)||((w&0x7f000000)==0x34000000&&(w&31)==p_vis)||(w&0xff00001f)==0x54000001)){
   uint64_t target=branch_target(w,pc);
   if(target>call&&target<preroll_end)saw_guard=true;
  }
 }
 if(!saw_guard)return false;
 uint64_t store_scan=call+4;unsigned q_reg=32;
 for(uint64_t pc=call+4;pc+4<=std::min<uint64_t>(preroll_end,call+24);pc+=4){
  uint32_t w=image.word(pc);
  if((w&0xffc003e0)==0x3dc003e0){q_reg=w&31;continue;}
  if((w&0xfc000000)==0x14000000){store_scan=branch_target(w,pc);break;}
 }
 if(q_reg>=32||store_scan<preroll.value||store_scan>=preroll_end)return false;
 int32_t bounds=0;
 for(uint64_t pc=store_scan;pc+4<=std::min<uint64_t>(preroll_end,store_scan+16);pc+=4){
  uint32_t w=image.word(pc);
  if((w&0xffe00c00)==0x3c800000&&((w>>5)&31)==this_reg&&(w&31)==q_reg){
   int32_t imm=int32_t((w>>12)&0x1ff);if(imm&0x100)imm-=0x200;
   if(imm>0){bounds=imm;break;}
  }
  if((w&0xffc00000)==0x3d800000&&((w>>5)&31)==this_reg&&(w&31)==q_reg){
   int32_t imm=int32_t(((w>>10)&0xfff)*16);
   if(imm>0){bounds=imm;break;}
  }
 }
 if(bounds<=0)return false;
 out={live+uintptr_t(paint.value),live+uintptr_t(preroll.value),live+uintptr_t(children.value),state_offset,visible_offset,uint32_t(bounds)};
 return true;
}
static bool plan_badge_monochrome(const ElfImage&image,uintptr_t live,const BadgePlan&plan,
                                  uintptr_t badge_base,std::vector<uint8_t>&payload,std::vector<Patch>&out,
                                  std::string&diagnostic){
 auto fail=[&](const char*msg){diagnostic+=std::string("badge monochrome: ")+msg+"; ";return false;};
 if(!badge_base||payload.size()<std::max<size_t>(plan.text_branch+4,plan.bg_branch+4))return fail("adapter payload missing");

 // Validate Paint.color= writes float32 (r, g, b, 1-a) at Paint._data + {4, 8, 0xc, 0x10}.
 auto paint_setters=image.named("Paint.color=");
 if(paint_setters.size()!=1||!dart_frame(image,paint_setters.front()))return fail("Paint.color= unresolved");
 const auto&paint_setter=paint_setters.front();
 const uint64_t ps_start=paint_setter.value,ps_end=image.symbol_end(paint_setter);
 std::vector<std::pair<uint64_t,uint32_t>> float_stores;
 for(uint64_t pc=ps_start;pc+4<=ps_end;pc+=4){
  uint32_t w=image.word(pc);
  if((w&0xffe0fc00)!=0xbc206800)continue; // str sT, [xBuf, xOff]
  unsigned st=w&31,buf=(w>>5)&31,off=(w>>16)&31;
  bool has_fcvt=false,has_buf=false;int64_t imm=-1;
  for(uint64_t q=pc>ps_start+24?pc-24:ps_start;q<pc;q+=4){
   uint32_t p=image.word(q);
   if((p&0xfffffc00)==0x1e624000&&(p&31)==st)has_fcvt=true;
   if((p&0xfffffc00)==0xf8407000&&(p&31)==buf)has_buf=true;
   if((p&0xffc00000)==0x91000000&&(p&31)==off)imm=(p>>10)&0xfff;
  }
  if(has_fcvt&&has_buf&&imm>=0)float_stores.emplace_back(pc,uint32_t(imm));
 }
 if(float_stores.size()!=4||float_stores[0].second!=4||float_stores[1].second!=8||
    float_stores[2].second!=0xc||float_stores[3].second!=0x10)return fail("Paint._data float layout changed");
 bool has_inv_alpha=false;
 for(uint64_t pc=float_stores[2].first+4;pc+8<=float_stores[3].first;pc+=4){
  uint32_t w0=image.word(pc),w1=image.word(pc+4);
  if((w0&0xffffffe0)==0x1e6e1000&&(w1&0xffe0fc00)==0x1e603800&&((w1>>5)&31)==(w0&31)){has_inv_alpha=true;break;}
 }
 if(!has_inv_alpha)return fail("Paint._data inverted alpha check failed");

 // Locate _MessageBoxPainter.getColorPaint's style store (Paint._data + 0x1c) after Paint.color=.
 auto getters=image.named("_MessageBoxPainter.getColorPaint");
 if(getters.size()!=1||!dart_frame(image,getters.front()))return fail("getColorPaint unresolved");
 const auto&getter=getters.front();
 auto color_calls=direct_calls(image,getter,paint_setter.value);
 if(color_calls.size()!=1)return fail("getColorPaint Paint.color= call missing or ambiguous");
 const uint64_t gp_end=image.symbol_end(getter);
 uint64_t bg_site=0;unsigned bg_buf=32,bg_off=32;
 for(uint64_t pc=color_calls.front()+4;pc+4<=gp_end;pc+=4){
  uint32_t w=image.word(pc);
  if((w&0xffe0fc1f)!=0xb820681f)continue; // str wzr, [xBuf, xOff]
  unsigned buf=(w>>5)&31,off=(w>>16)&31;
  if(buf>=29||off>=29||buf==off||buf==16||buf==17||off==16||off==17)continue;
  bool has_off=false,has_buf=false;
  for(uint64_t q=pc>color_calls.front()+12?pc-12:color_calls.front()+4;q<pc;q+=4){
   uint32_t p=image.word(q);
   if((p&0xfffffc1f)==(0x91007000u|off))has_off=true; // add xOff, xBase, #0x1c
   if((p&0xfffffc1f)==(0xf8407000u|buf))has_buf=true; // ldur xBuf, [xData, #7]
  }
  if(!has_off||!has_buf)continue;
  if(bg_site)return fail("getColorPaint style store ambiguous");
  bg_site=pc;bg_buf=buf;bg_off=off;
 }
 if(!bg_site)return fail("getColorPaint style store unresolved");

 // Validate Color 48-byte layout, header tag and TLAB top via Color.withAlpha.
 auto with_alphas=image.named("Color.withAlpha");
 if(with_alphas.size()!=1||!dart_frame(image,with_alphas.front()))return fail("Color.withAlpha unresolved");
 const auto&with_alpha=with_alphas.front();
 const uint64_t wa_end=image.symbol_end(with_alpha);
 uint64_t alloc_call=0;uint32_t color_tag=0,tlab_top=0;
 for(uint64_t pc=with_alpha.value;pc+4<=wa_end;pc+=4){
  uint32_t w=image.word(pc);
  if((w&0xfc000000)!=0x94000000)continue;
  uint64_t stub=branch_target(w,pc);
  if(!image.executable(stub,12))continue;
  uint32_t w0=image.word(stub),w1=image.word(stub+4),w2=image.word(stub+8);
  if((w0&0xffe0001f)!=0xd2800002||(w1&0xffe0001f)!=0xf2a00002||(w2&0xfc000000)!=0x14000000)continue;
  uint32_t tag=uint32_t(((w0>>5)&0xffff)|(((w1>>5)&0xffff)<<16));
  if((tag&0xff)!=0x1c||((tag>>8)&0xf)!=3)continue;
  uint64_t alloc=branch_target(w2,stub+8);
  if(!image.executable(alloc,12)||image.word(alloc)!=0xd3482c44||image.word(alloc+4)!=0xd37cec84||
     (image.word(alloc+8)&0xffc07fff)!=0xa9401740)continue;
  uint32_t top=((image.word(alloc+8)>>15)&0x7f)*8;
  if(!top||top>0x3f8||(top%8)!=0)continue;
  if(alloc_call)return fail("Color.withAlpha allocation ambiguous");
  alloc_call=pc;color_tag=tag;tlab_top=top;
 }
 if(!alloc_call)return fail("Color allocation stub or TLAB offset unresolved");
 bool has_cs=false;std::vector<uint32_t> channel_offs;
 for(uint64_t pc=alloc_call+4;pc+4<=wa_end;pc+=4){
  uint32_t w=image.word(pc);
  if((w&0xffe00fe0)==0xb8000000){
   int64_t off=instruction_immediate(w);
   if(off==0x27)has_cs=true;
   else return fail("Color.withAlpha unexpected word store");
  }else if((w&0xffe00fe0)==0xfc000000){
   int64_t off=instruction_immediate(w);
   if(off<0)return fail("Color.withAlpha negative double store");
   channel_offs.push_back(uint32_t(off));
  }
 }
 if(!has_cs||channel_offs.size()!=4||channel_offs[0]!=7||channel_offs[1]!=0xf||
    channel_offs[2]!=0x17||channel_offs[3]!=0x1f)return fail("Color field layout changed");

 // Validate TextStyle.color sits at compressed offset +0xb via TextStyle.getTextStyle.
 auto get_styles=image.named("TextStyle.getTextStyle");
 auto fallbacks=image.named("TextStyle.fontFamilyFallback");
 if(get_styles.size()!=1||fallbacks.empty()||!dart_frame(image,get_styles.front()))return fail("TextStyle.getTextStyle unresolved");
 const auto&get_style=get_styles.front();
 std::vector<uint64_t> fb_calls;
 for(const auto&fb:fallbacks){
  auto hits=direct_calls(image,get_style,fb.value);
  fb_calls.insert(fb_calls.end(),hits.begin(),hits.end());
 }
 if(fb_calls.size()!=1)return fail("TextStyle.fontFamilyFallback edge missing");
 unsigned tmp_reg=0;int64_t this_slot=0;uint64_t tmp_len=0;
 bool has_this_slot=false;
 for(uint64_t pc=get_style.value+8;pc+4<=get_style.value+32;pc+=4){
  if(decode_fp_store_at(image,pc,1,tmp_reg,this_slot,tmp_len)){has_this_slot=true;break;}
 }
 if(!has_this_slot)return fail("TextStyle.getTextStyle receiver slot unresolved");
 bool color_off_ok=false;
 for(uint64_t pc=get_style.value+12;pc+12<=fb_calls.front();pc+=4){
  unsigned this_reg=0;int64_t slot=0;uint64_t len=0;
  if(!decode_fp_load_at(image,pc,-1,this_reg,slot,len)||slot!=this_slot)continue;
  for(uint64_t q=pc+len;q+8<=std::min(fb_calls.front(),pc+len+16);q+=4){
   uint32_t w0=image.word(q),w1=image.word(q+4);
   if((w0&0xffe00c00)==0xb8400000&&((w0>>5)&31)==this_reg){
    unsigned dst=w0&31;
    color_off_ok=(instruction_immediate(w0)==0xb&&w1==(0x8b1c8000u|(dst<<5)|dst));
    break;
   }
  }
  if(color_off_ok)break;
 }
 if(!color_off_ok)return fail("TextStyle.color offset +0xb unproven");

 // Locate _MessageBoxPainter._drawText's unique TextStyle.copyWith call + return spill.
 auto draws=image.named("_MessageBoxPainter._drawText");
 auto copies=image.named("TextStyle.copyWith");
 if(draws.size()!=1||copies.size()!=1||!dart_frame(image,draws.front()))return fail("_MessageBoxPainter._drawText unresolved");
 auto copy_calls=direct_calls(image,draws.front(),copies.front().value);
 if(copy_calls.size()!=1)return fail("_drawText TextStyle.copyWith call missing or ambiguous");
 uint64_t text_site=copy_calls.front()+4;
 unsigned text_reg=0;int64_t text_slot=0;uint64_t text_len=0;
 if(!decode_fp_store_at(image,text_site,0,text_reg,text_slot,text_len)||(text_len!=4&&text_len!=8))
  return fail("_drawText TextStyle return spill unresolved");

 auto put=[&](uint16_t off,uint32_t w){memcpy(payload.data()+off,&w,4);};
 uint32_t text_ret=0,bg_ret=0;
 if(!encode_relative(0x14000000,badge_base+plan.text_branch,live+text_site+text_len,1,text_ret)||
    !encode_relative(0x14000000,badge_base+plan.bg_branch,live+bg_site+4,1,bg_ret))
  return fail("adapter branch out of range");
 put(plan.color_tag,0xd2800010u|((color_tag&0xffffu)<<5));
 put(plan.color_tag+4,0xf2a00010u|(((color_tag>>16)&0xffffu)<<5));
 put(plan.tlab_load,0xa9400f42u|((tlab_top/8)<<15));
 put(plan.tlab_store,0xf9000351u|((tlab_top/8)<<10));
 put(plan.text_replay,image.word(text_site));
 put(plan.text_replay+4,text_len==8?image.word(text_site+4):0xd503201fu);
 put(plan.text_branch,text_ret);
 put(plan.bg_replay,image.word(bg_site));
 put(plan.bg_addr,0x8b000010u|(bg_off<<16)|(bg_buf<<5));
 put(plan.bg_branch,bg_ret);
 std::vector<Patch> patches;
 if(!add_widget_branch(image,live,text_site,badge_base+plan.text_entry,32,false,patches)||
    !add_widget_branch(image,live,bg_site,badge_base+plan.bg_entry,32,false,patches))
  return fail("patch branch out of range");
 out.insert(out.end(),patches.begin(),patches.end());
 return true;
}

static bool is_dart_value_reg(unsigned reg){
 return reg<29&&reg!=15&&reg!=16&&reg!=17&&reg!=18&&reg!=21&&reg!=22&&reg!=26&&reg!=27&&reg!=28;
}
static bool is_control_or_pcrel(uint32_t w){
 if((w&0x7c000000)==0x14000000||(w&0xff000010)==0x54000000||
    (w&0x7e000000)==0x34000000||(w&0x7e000000)==0x36000000||
    (w&0xfe1ffc1f)==0xd61f0000||(w&0xfffffc1f)==0xd63f0000||
    (w&0x1f000000)==0x10000000||(w&0x3b000000)==0x18000000)return true;
 if((w&0x1fe00000)==0x1a000000||(w&0x1fe00000)==0x1a400000||(w&0x1fe00000)==0x1a800000)return true;
 return false;
}
struct PreviewJoin {
 uint64_t safepoint=0,join=0;
 unsigned in_reg=0;
 uint32_t join_word=0;
};
static bool decode_preview_join(const ElfImage&image,uint64_t begin,uint64_t end,uint64_t call_pc,PreviewJoin&out){
 if(call_pc<begin||call_pc+8>end)return false;
 const uint64_t safepoint=call_pc+4;
 auto writes_gp=[](uint32_t w,unsigned target){
  Roles r=roles(w);if(!r.known)return false;
  for(unsigned i=0;i<r.writes;i++)if(r.write[i].bank==0&&((w>>r.write[i].shift)&31)==target)return true;
  return false;
 };
 auto has_incoming_cond_branch=[&](uint64_t target){
  for(uint64_t pc=begin;pc<call_pc;pc+=4){
   uint32_t w=image.word(pc);
   if(((w&0xff000010)==0x54000000||(w&0x7e000000)==0x34000000||(w&0x7e000000)==0x36000000)&&branch_target(w,pc)==target)return true;
  }
  return false;
 };
 auto validate_alt=[&](uint64_t alt_begin,uint64_t alt_end,unsigned reg){
  if(alt_begin>=alt_end||alt_end-alt_begin>64)return false;
  bool wrote=false;
  for(uint64_t pc=alt_begin;pc<alt_end;pc+=4){
   uint32_t w=image.word(pc);
   if((w&0x7c000000)==0x14000000||(w&0xff000010)==0x54000000||
      (w&0x7e000000)==0x34000000||(w&0x7e000000)==0x36000000||
      (w&0xfe1ffc1f)==0xd61f0000||(w&0xfffffc1f)==0xd63f0000)return false;
   if(writes_gp(w,reg))wrote=true;
  }
  return wrote;
 };
 uint32_t w1=image.word(safepoint);
 unsigned in_reg=0;uint64_t join=0;
 if((w1&0xfc000000)==0x14000000){
  in_reg=0;join=branch_target(w1,safepoint);
  if(join<safepoint+8||join>=end||!validate_alt(safepoint+4,join,in_reg))return false;
 }else if((w1&0xffffffe0)==0xaa0003e0&&is_dart_value_reg(w1&31)&&safepoint+8<=end){
  in_reg=w1&31;
  uint32_t w2=image.word(safepoint+4);
  if((w2&0xfc000000)==0x14000000){
   join=branch_target(w2,safepoint+4);
   if(join<safepoint+12||join>=end||!validate_alt(safepoint+8,join,in_reg))return false;
  }else if(has_incoming_cond_branch(safepoint+4)){
   join=safepoint+4;
  }else return false;
 }else if(has_incoming_cond_branch(safepoint)){
  in_reg=0;join=safepoint;
 }else return false;
 if(join+4>end)return false;
 uint32_t jw=image.word(join);
 if(is_control_or_pcrel(jw))return false;
 Roles r=roles(jw);
 if(!r.known)return false;
 const uint32_t allowed_reads=(1u<<in_reg)|(1u<<15)|(1u<<21)|(1u<<22)|(1u<<26)|(1u<<27)|(1u<<28)|(1u<<29)|(1u<<31);
 const uint32_t forbidden_writes=(1u<<in_reg)|(1u<<15)|(1u<<16)|(1u<<17)|(1u<<18)|(1u<<21)|(1u<<22)|(1u<<26)|(1u<<27)|(1u<<28)|(1u<<29)|(1u<<30)|(1u<<31);
 for(unsigned i=0;i<r.reads;i++)if(r.read[i].bank!=0||!(allowed_reads&(1u<<((jw>>r.read[i].shift)&31))))return false;
 for(unsigned i=0;i<r.writes;i++)if(r.write[i].bank==0&&(forbidden_writes&(1u<<((jw>>r.write[i].shift)&31))))return false;
 out={safepoint,join,in_reg,jw};
 return true;
}

static bool plan_preview_glass(const ElfImage&image,uintptr_t live,const PreviewPlan&plan,
                               uint32_t context_slot_pc,uintptr_t preview_base,
                               std::vector<uint8_t>&payload,std::vector<Patch>&out,std::string&diagnostic){
 auto fail=[&](const char*msg){diagnostic+=std::string("folder preview glass: ")+msg+"; ";return false;};
 if(!context_slot_pc||!preview_base||payload.size()<size_t(plan.default_return_slot)+8||payload.size()<size_t(plan.pair_return_slot)+8)
  return fail("adapter payload or context slot missing");
 auto owners=image.named("FolderPreviewIcon._buildIconItem");
 const size_t owner_count=owners.size();
 append_class_helpers(image,"FolderPreviewIcon._buildIconItem",owners);
 auto find_owner=[&](size_t begin)->const Symbol*{
  for(size_t i=begin;i<owners.size();i++)
   if(context_slot_pc>=owners[i].value&&context_slot_pc<image.symbol_end(owners[i]))return &owners[i];
  return nullptr;
 };
 const Symbol*owner=find_owner(0);
 if(!owner&&owner_count){
  size_t before=owners.size();
  append_private_class_helpers(image,"FolderPreviewIcon._buildIconItem",owners);
  owner=find_owner(before);
 }
 if(!owner||!dart_frame(image,*owner))return fail("_buildIconItem owner unresolved");
 const uint64_t begin=owner->value,end=image.symbol_end(*owner);
 auto calls_in=[&](uint64_t lo,uint64_t hi,const char*callee){
  std::set<uint64_t> targets;
  for(const auto&s:image.named(callee))targets.insert(s.value);
  std::vector<uint64_t> hits;
  if(targets.empty())return hits;
  for(uint64_t pc=lo;pc+4<=hi;pc+=4){
   uint32_t w=image.word(pc);
   if((w&0xfc000000)==0x94000000&&targets.count(branch_target(w,pc)))hits.push_back(pc);
  }
  return hits;
 };
 auto disable_calls=calls_in(begin,end,"IconDisableFilter.buildDisableIcon");
 if(disable_calls.size()!=1)return fail("buildDisableIcon call missing or ambiguous");
 PreviewJoin def_join;
 if(!decode_preview_join(image,begin,end,disable_calls.front(),def_join))
  return fail("default icon join unresolved");
 auto put32=[&](uint16_t off,uint32_t w){memcpy(payload.data()+off,&w,4);};
 auto put64=[&](uint16_t off,uint64_t v){memcpy(payload.data()+off,&v,8);};
 uint32_t def_ret_branch=0;
 if(!encode_relative(0x14000000,preview_base+plan.default_branch,live+def_join.join+4,1,def_ret_branch))
  return fail("default continuation branch out of range");
 std::vector<Patch> patches;
 if(!add_widget_branch(image,live,def_join.join,preview_base+plan.default_entry,HG_PREVIEW_GLASS,false,patches))
  return fail("default entry branch out of range");
 put64(plan.default_return_slot,uint64_t(live+def_join.safepoint));
 put32(plan.default_in_move,0xaa0003e0u|(def_join.in_reg<<16));
 put32(plan.default_out_move,0xaa0003e0u|def_join.in_reg);
 put32(plan.default_replay,def_join.join_word);
 put32(plan.default_branch,def_ret_branch);

 bool pair_ok=false;
 auto pair_calls=calls_in(begin,end,"PairUtils.buildPairIconWidget");
 auto default_builders=calls_in(begin,end,"FolderPreviewIcon._buildDefaultIconWidget");
 if(pair_calls.size()==1&&default_builders.size()==1&&pair_calls.front()<default_builders.front()){
  auto badge_calls=calls_in(pair_calls.front()+4,default_builders.front(),"BadgeIconMixin.buildBadgeIcon");
  PreviewJoin pair_join;
  uint32_t pair_ret_branch=0;
  if(badge_calls.size()==1&&decode_preview_join(image,begin,end,badge_calls.front(),pair_join)&&
     pair_join.join!=def_join.join&&pair_join.safepoint!=def_join.safepoint&&
     encode_relative(0x14000000,preview_base+plan.pair_branch,live+pair_join.join+4,1,pair_ret_branch)&&
     add_widget_branch(image,live,pair_join.join,preview_base+plan.pair_entry,HG_PREVIEW_GLASS,false,patches)){
   put64(plan.pair_return_slot,uint64_t(live+pair_join.safepoint));
   put32(plan.pair_in_move,0xaa0003e0u|(pair_join.in_reg<<16));
   put32(plan.pair_out_move,0xaa0003e0u|pair_join.in_reg);
   put32(plan.pair_replay,pair_join.join_word);
   put32(plan.pair_branch,pair_ret_branch);
   pair_ok=true;
  }
 }
 if(!pair_ok){
  put64(plan.pair_return_slot,uint64_t(preview_base));
  diagnostic+="folder preview pair path skipped; ";
 }
 out.insert(out.end(),patches.begin(),patches.end());
 return true;
}

bool resolve_program(const char*path,uintptr_t live,const Program&program,Resolved&out,bool allocate){
 ElfImage image;std::string error;if(!image.load(path,error)){out.diagnostic=error;return false;}
 {auto entry=image.named("Dart_CreateIsolateGroup");if(entry.size()==1&&image.executable(entry.front().value,16))out.isolate_group_entry=live+uintptr_t(entry.front().value);}
 if(!image.named("_ZNK7flutter19OverlayTrackerLayer5PaintERNS_12PaintContextE").empty()&&!locate_overlay_tracker(image,live,out.overlay_tracker)){
  out.overlay_tracker={};out.diagnostic+="OverlayTrackerLayer export ABI unresolved; ";
 }
 SceneFrame scene;
 const char*scene_failure=program.config_count?locate_scene_frame(image,scene):nullptr;
 if(scene_failure)scene=SceneFrame{};
 Locator locator(image,program,scene.marks);out.addresses.resize(program.anchor_count);
 for(size_t i=0;i<program.anchor_count;i++)out.addresses[i]=locator.resolve(i);
 SharedCapture layout;
 bool shared_lookup=program.config_count&&shared_icon_lookup(image,program,out,layout);
 out.shared_icon_lookup=shared_lookup;
 size_t page=size_t(sysconf(_SC_PAGESIZE));std::set<uint32_t>pages;
 for(size_t i=0;i<program.unit_count;i++)if(program.units[i].shadow){const auto&u=program.units[i];for(uint32_t at=u.source&~uint32_t(page-1),end=(u.source+u.size+page-1)&~uint32_t(page-1);at<end;at+=uint32_t(page))pages.insert(at);}
 size_t span=pages.size()*page;out.shadow_size=span;
 out.shadow=allocate&&span?reserve_near(live,span):live+0x3000000;
 if(span&&!out.shadow){out.diagnostic="no nearby private adapter range";return false;}
 size_t next=0;for(uint32_t at:pages)out.adapter_pages.emplace_back(at,out.shadow+(next++)*page);
 uint32_t ready=0;for(size_t i=0;i<program.group_count;i++)ready|=program.groups[i];
 if(scene_failure){
  ready&=~2u;
  out.diagnostic+=std::string("Dart scene frame ABI: ")+scene_failure+"; ";
 }
 for(size_t i=0;i<program.constraint_count;i++){
  const auto&c=program.constraints[i];uint32_t left=out.addresses[size_t(c.left)];bool valid=false;
  if(c.kind==ConstraintKind::VirtualSlot){
   // The anchor recipe fixes LDR Xt,[Xn,#imm]; only the slot may move.
   bool decoded=false;int64_t value=left?instruction_immediate(image.word(left),&decoded):0;
   valid=decoded&&(image.word(left)&0xffc00000)==0xf9400000&&value>0&&size_t(c.delta)<out.virtual_slots.size();
   if(valid)out.virtual_slots[size_t(c.delta)]=uint32_t(value);
   else {ready&=~c.group;out.diagnostic+="engine virtual-call slot unresolved; ";}
   continue;
  }
  if(c.kind==ConstraintKind::SameOwner){
   if(shared_lookup&&program.anchors[c.left].source==0x1c89bc8)continue;
   uint32_t right=c.right>=0?out.addresses[size_t(c.right)]:0;
   uint64_t lo=left?image.owner_entry(left):0,ro=right?image.owner_entry(right):0;
   valid=lo&&lo==ro;
   if(!valid){ready&=~c.group;out.diagnostic+="Dart frame-slot owner mismatch; ";}
   continue;
  }
  if(c.right<0){bool decoded=false;int64_t value=instruction_immediate(image.word(left),&decoded);valid=left&&decoded&&(c.kind==ConstraintKind::Minimum?value>=c.delta:value==c.delta);}
  else {uint32_t right=out.addresses[size_t(c.right)];valid=left&&right&&int64_t(left)-int64_t(right)==c.delta;}
  if(!valid){ready&=~c.group;out.diagnostic+=c.kind==ConstraintKind::Minimum?"Dart frame is smaller than the adapter ABI requires; ":c.right<0?"Dart object/frame layout constraint failed; ":"Dart allocation return-PC constraint failed; ";}
 }
 auto target_address=[&](const Target&t)->uint64_t{
  if(t.kind==1)return adapter_address(out,t.source);
  if(t.anchor<0||size_t(t.anchor)>=out.addresses.size()||!out.addresses[size_t(t.anchor)])return 0;
  uint64_t address=out.addresses[size_t(t.anchor)];
  if(t.kind==2)return live+branch_target(image.word(address),address);
  if(t.kind==3)return live+address+t.source;
  return live+address;
 };
 std::vector<std::vector<uint8_t>>payloads;payloads.reserve(program.unit_count);std::vector<uintptr_t>locations;
 std::vector<bool>selected(program.unit_count,true);
 bool preview_capture_ok=true;
 constexpr unsigned wrap_groups=HG_WIDGET_VECTOR|HG_WIDGET_COMPOUND;
 std::vector<std::pair<unsigned,const char*>>unresolved_wrapping;
 for(size_t i=0;i<program.unit_count;i++){
  const auto&unit=program.units[i];uintptr_t address=unit.shadow?adapter_address(out,unit.source):(unit.anchor>=0&&out.addresses[size_t(unit.anchor)]?live+out.addresses[size_t(unit.anchor)]:0);
  locations.push_back(address);payloads.emplace_back(unit.bytes,unit.bytes+unit.size);
  if(shared_lookup&&(unit.source==0x1c89bc8||!strcmp(unit.label,".source_tag"))){selected[i]=false;continue;}
  // x1 becomes the capture key. Preserve the model in x2 for the
  // repaint adapter instead of just removing the type guard.
  if(shared_lookup&&!unit.shadow&&address&&unit.size==4){
   for(unsigned path=0;path<2;path++)if(address==live+layout.key_calls[path]-16&&layout.models[path]==1){
    uint32_t move=0xaa0103e2;
    memcpy(payloads.back().data(),&move,4);
   }
  }
  bool wrap_unit=program.widget_wrap&&i==program.widget_wrap->unit;
  if(wrap_unit&&(ready&HG_WIDGET_COMPOUND)){selected[i]=false;continue;}
  if(unit.guard>=0){
   if(locator.candidates(size_t(unit.guard))>1){ready&=~uint32_t(unit.group);out.diagnostic+=std::string(unit.label)+": ambiguous layout; ";}
   selected[i]=(out.addresses[size_t(unit.guard)]!=0)==unit.when_guard_matches;
   if(!selected[i])continue;
  }
  bool ok=address&&(unit.shadow||image.executable(address-live,unit.size));
  for(unsigned j=0;j<unit.relocation_count&&ok;j++){
   const auto&r=unit.relocations[j];uint64_t dest=target_address(r.target);uint32_t word=0;
   if(size_t(r.offset)+4>unit.size||!dest){ok=false;break;}
   if(r.kind==8)word=image.word(dest-live);
   else if(r.kind==9||r.kind==10){
    uint32_t original=image.word(dest-live),reg=original&31;
    if(r.kind==9){
     ok=(original&0xffe00fe0)==0xf80003a0&&reg<29; // stur xReg,[Dart FP,#slot]
     word=(r.original&0xfffffc00)|(reg<<5)|reg; // orr wReg,wReg,#0xffffff
    }else{
     ok=(original&0xffffffe0)==0x36000040&&reg<29; // tbz wReg,#0,store
     word=0x92800020|reg; // Dart Smi(-1), the default white ARGB
    }
   }else if(r.kind==11){
    int64_t slot=0;
    ok=(r.original&0xffe00000)==0x92800000&&decode_frame_slot_anchor(image,dest-live,slot);
    if(ok)word=(r.original&0xffe0001f)|((uint32_t(~slot)&0xffffu)<<5);
   }
   else ok=encode_relative(r.original,address+r.offset,dest,r.kind,word);
   if(!ok){char detail[192];snprintf(detail,sizeof(detail),"relocation source=%x+%x kind=%u pc=%llx destination=%llx; ",unit.source,r.offset,r.kind,(unsigned long long)(address+r.offset),(unsigned long long)dest);out.diagnostic+=detail;}
   if(ok)memcpy(payloads.back().data()+r.offset,&word,4);
  }
  if(!ok){
   const bool preview_cap_unit=program.preview_capture_plan&&(i==program.preview_capture_plan->shadow_unit||i==program.preview_capture_plan->layers_unit||i==program.preview_capture_plan->window_unit);
   const bool large_sf_unit=program.preview_capture_plan&&i==program.preview_capture_plan->large_eligible_unit;
   if(wrap_unit)selected[i]=false;
   else if(preview_cap_unit){
    preview_capture_ok=false;selected[i]=false;
    out.diagnostic+=std::string(unit.label)+": preview capture fallback unresolved; ";
   }else if(large_sf_unit){
    selected[i]=false;
    out.diagnostic+=std::string(unit.label)+": large icon SF route unresolved; ";
   }else{
    ready&=~uint32_t(unit.group);
    if(program.widget_wrap&&(unit.group&wrap_groups)){
     selected[i]=false;unresolved_wrapping.emplace_back(unit.group,unit.label);
    }else out.diagnostic+=std::string(unit.label)+": unresolved address/relocation; ";
   }
  }
 }
 if(program.widget_wrap){
  const auto&wrap=*program.widget_wrap;
  if((ready&HG_WIDGET_ARTWORK)&&plan_background_filter(image,live,out.addresses[size_t(wrap.image_filter_anchor)],
    adapter_address(out,wrap.image_filter),out.patches)){
   for(size_t i=0;i<program.unit_count;i++)if(program.units[i].anchor==wrap.image_filter_anchor)selected[i]=false;
   out.adapted_widget_paths|=HG_WIDGET_ARTWORK;
  }
  if((ready&4)&&!(ready&HG_WIDGET_VECTOR)){
   uint64_t source=out.addresses[size_t(wrap.filter_anchor)];
   if(source&&plan_vector_filters(image,live,live+source,out.patches))out.adapted_widget_paths|=HG_WIDGET_VECTOR;
  }
  if(selected[wrap.unit]){
   if((ready&4)&&plan_compound_wrapping(image,live,wrap,out))out.adapted_widget_paths|=HG_WIDGET_COMPOUND;
   selected[wrap.unit]=(out.adapted_widget_paths&HG_WIDGET_COMPOUND)!=0;
  }
  ready|=out.adapted_widget_paths;
 }
 for(const auto&failure:unresolved_wrapping)if(!(out.adapted_widget_paths&failure.first))out.diagnostic+=std::string(failure.second)+": unresolved address/relocation; ";
 std::array<uint32_t,HG_CAPTURE_CONFIG_WORDS>config{};std::array<bool,HG_CAPTURE_CONFIG_WORDS>known{};
 for(size_t i=0;i<program.config_count;i++){
  const auto&rule=program.config[i];uint32_t pc=rule.anchor>=0?out.addresses[size_t(rule.anchor)]:0;uint64_t value=0;bool valid=pc!=0;
  if(valid&&rule.kind==1){
   uint64_t callee=branch_target(image.word(pc),pc);uint32_t first=image.word(callee),second=image.word(callee+4),third=image.word(callee+8);
   valid=(first&0xff80001f)==0xd2800002&&(second&0xff80001f)==0xf2800002&&(third&0xfc000000)==0x14000000;
   uint64_t tag=uint64_t(instruction_immediate(first))|(uint64_t((second>>5)&65535)<<(((second>>21)&3)*16));
   valid=valid&&((tag&255)==(rule.source_tag&255))&&(((tag>>8)&15)>=((rule.source_tag>>8)&15));value=tag>>12;
  }else if(valid){bool decoded=false;value=uint64_t(instruction_immediate(image.word(pc),&decoded));valid=decoded;}
  if(valid&&rule.subtract_slot>=0)value-=config[size_t(rule.subtract_slot)];
  if(valid&&rule.slot<config.size()){config[rule.slot]=uint32_t(value);known[rule.slot]=true;}
 }
 if(program.config_count){
  bool snapshot=known[9];for(unsigned i=0;i<=6;i++)snapshot=snapshot&&known[i];for(unsigned i=10;i<=14;i++)snapshot=snapshot&&known[i]&&config[i]<2048;
  snapshot=snapshot&&config[0]<config[3]&&config[3]+3==config[2]&&config[3]+4==config[4]&&config[4]+2==config[1]&&known[15]&&config[15]>config[1]&&config[15]-config[1]<16;
  bool widget=known[7]&&known[8]&&config[7]&&config[8]<64;
  for(unsigned i=16;i<=30;i++)widget=widget&&known[i]&&config[i]>0&&config[i]<0x10000;
  if(!snapshot){ready&=~2u;out.diagnostic+="snapshot allocation/layout graph unresolved; ";}
  for(unsigned slot:{HG_CAPTURE_CLIP_SUPERELLIPSE,HG_CAPTURE_OPACITY,HG_CAPTURE_CLIP_RRECT,HG_CAPTURE_COLOR_FILTER}){
   if(!known[slot]||config[slot]<=config[0]||config[slot]>=config[15]){
    ready&=~2u;out.diagnostic+="local icon layer allocation ABI unresolved; ";break;
   }
  }
  if(!widget){ready&=~4u;out.diagnostic+="Android container layout unresolved; ";}
  config[HG_CAPTURE_LAYER_SLOT]=uint32_t(scene.layer);
  config[HG_CAPTURE_BOUNDS_SLOT]=uint32_t(scene.bounds);
  config[HG_CAPTURE_ROUND_SLOT]=uint32_t(scene.round);
  config[HG_CAPTURE_VIEW_SLOT]=uint32_t(scene.view);
  for(size_t i=0;i<program.unit_count;i++)if(program.units[i].source==program.config_source){
   if(payloads[i].size()==sizeof(config))memcpy(payloads[i].data(),config.data(),sizeof(config));
   else {ready&=~(2u|4u|uint32_t(HG_WIDGET_MONOCHROME));out.diagnostic+="capture configuration payload size mismatch; ";}
  }
 }
 // Each monochrome route still needs the common widget adapters.
 if(!(ready&4))ready&=~uint32_t(HG_WIDGET_MONOCHROME);
 // Preview glass draws the shortcut glass beneath the styled foreground.
 if(!(ready&HG_ICON_STYLE))ready&=~uint32_t(HG_PREVIEW_GLASS);
 if(program.badge_plan&&(ready&32u)){
  const auto&bp=*program.badge_plan;
  if(!selected[bp.unit]||!plan_badge_monochrome(image,live,bp,locations[bp.unit],payloads[bp.unit],out.patches,out.diagnostic)){
   ready&=~32u;selected[bp.unit]=false;
  }
 }
 if(program.preview_plan&&(ready&HG_PREVIEW_GLASS)){
  const auto&pp=*program.preview_plan;
  uint32_t ctx_pc=pp.context_slot_anchor>=0&&size_t(pp.context_slot_anchor)<out.addresses.size()?out.addresses[size_t(pp.context_slot_anchor)]:0;
  if(!selected[pp.unit]||!plan_preview_glass(image,live,pp,ctx_pc,locations[pp.unit],payloads[pp.unit],out.patches,out.diagnostic)){
   ready&=~uint32_t(HG_PREVIEW_GLASS);selected[pp.unit]=false;
  }
 }
 if(!(ready&HG_PREVIEW_GLASS))ready&=~uint32_t(HG_LARGE_ICON_GLASS|HG_STRETCHED_ICON_GLASS);
 if((ready&4)&&program.widget_wrap&&!image.named("DensitySemantics.layoutDensity").empty()&&
    !plan_widget_layout_density(image,live,out.patches))out.diagnostic+="Android widget layout-density conversion unresolved; ";
 if((ready&2)&&!strcmp(program.image,"libhyper_os_flutter.so")){
  if(!material_frame_info(image)){
   ready&=~2u;out.diagnostic+="material screen-transform FrameInfo ABI unresolved; ";
  }
  if(!material_glass_cache(image)){
   ready&=~2u;out.diagnostic+="material glass cache ABI unresolved; ";
  }
 }
 if((ready&2)&&!strcmp(program.image,"libapp.so")){
  if(!capture_layer_hash_abi(image)){
   ready&=~2u;out.diagnostic+="detached capture layer identity ABI unresolved; ";
  }
  if(!recapture_return_boundary(image,live,out.patches)){
   ready&=~2u;out.diagnostic+="SF return reuse and release flow unresolved; ";
  }
  for(const char*name:{"SfAnimIconCapture._buildLayersFromIconInfo","SfWindowAnimImplementor.prepareIconLayers"})if(!prefer_live_boundary(image,live,name,out.patches,out.diagnostic)){
   ready&=~2u;out.diagnostic+="live icon boundary cache guard unresolved; ";break;
  }
  if(ready&2){
   uintptr_t repaint=0,material_scene=0,material_scroll=0,icon_retake=0,icon_register=0;
   for(size_t i=0;i<program.unit_count;i++){
    const auto&unit=program.units[i];
    if(!strcmp(unit.label,".maml_repaint"))repaint=adapter_address(out,unit.source);
    if(!strcmp(unit.label,".material_scene"))material_scene=adapter_address(out,unit.source);
    if(!strcmp(unit.label,".material_scroll"))material_scroll=adapter_address(out,unit.source);
    if(!strcmp(unit.label,".icon_retake"))icon_retake=adapter_address(out,unit.source);
    if(!strcmp(unit.label,".icon_register"))icon_register=adapter_address(out,unit.source);
   }
   if(!repaint||!plan_maml_repaint(image,live,repaint,out,shared_lookup?&layout:nullptr)){
    ready&=~2u;out.diagnostic+="MAML repaint registry or SF capture ABI unresolved; ";
   }else if(!material_scene||!plan_material_scene(image,live,material_scene,out.patches)){
    ready&=~2u;out.diagnostic+="material scene signal ABI unresolved; ";
   }else if(!material_scroll||!plan_material_scroll(image,live,material_scroll,out.patches)){
    ready&=~2u;out.diagnostic+="workspace scroll signal ABI unresolved; ";
   }else if(!icon_retake||!icon_register||!plan_icon_retake(image,live,icon_retake,icon_register,out,shared_lookup?&layout:nullptr)){
    // Without the guards, Hero flight copies keep stock GlobalKey reparenting.
    out.icon_retake={};out.diagnostic+="icon boundary GlobalKey guard unresolved; ";
   }
  }
 }
 // Static folder preview, large icon and stretched icon glass stay enabled
 // even when SF capture (group 2) is unavailable; only the SF capture
 // coupling (preview capture fallback and 2x2 SF animation eligibility) gates
 // on group 2.
 if(program.preview_capture_plan){
  const auto&pc=*program.preview_capture_plan;
  bool ok=preview_capture_ok&&(ready&2u)&&(ready&HG_PREVIEW_GLASS)&&
          selected[pc.shadow_unit]&&selected[pc.layers_unit]&&selected[pc.window_unit];
  auto same_owner=[&](int32_t a,int32_t b){
   uint32_t la=a>=0&&size_t(a)<out.addresses.size()?out.addresses[size_t(a)]:0;
   uint32_t lb=b>=0&&size_t(b)<out.addresses.size()?out.addresses[size_t(b)]:0;
   uint64_t oa=la?image.owner_entry(la):0,ob=lb?image.owner_entry(lb):0;
   return oa&&oa==ob;
  };
  if(ok&&(!same_owner(pc.layers_site,pc.layers_controller)||!same_owner(pc.window_site,pc.window_controller))){
   ok=false;
   out.diagnostic+="folder preview SF capture frame-slot owner mismatch; ";
  }
  if(!ok){
   selected[pc.shadow_unit]=selected[pc.layers_unit]=selected[pc.window_unit]=false;
   if((ready&2u)&&(ready&HG_PREVIEW_GLASS))out.diagnostic+="folder preview SF capture fallback disabled; ";
  }
  out.preview_capture_ready=ok;
  if(!(ready&2u)||!(ready&HG_LARGE_ICON_GLASS))selected[pc.large_eligible_unit]=false;
 }
 for(size_t i=0;i<program.unit_count;i++){
  const auto&unit=program.units[i];if(!selected[i]||!(ready&unit.group))continue;
  if(unit.shadow){
   if(allocate){uintptr_t begin=locations[i]&~uintptr_t(page-1),end=(locations[i]+unit.size+page-1)&~uintptr_t(page-1);if(mprotect(reinterpret_cast<void*>(begin),end-begin,PROT_READ|PROT_WRITE)){ready&=~uint32_t(unit.group);out.diagnostic+="private adapter mapping failed; ";continue;}memcpy(reinterpret_cast<void*>(locations[i]),payloads[i].data(),unit.size);}
  }else{
   uint16_t patch_group=(program.preview_capture_plan&&i==program.preview_capture_plan->large_eligible_unit)?2:unit.group;
   for(size_t offset=0;offset<unit.size;offset+=256){Patch patch{};patch.address=locations[i]+offset;patch.size=uint32_t(std::min<size_t>(256,unit.size-offset));patch.group=patch_group;memcpy(patch.bytes,payloads[i].data()+offset,patch.size);memcpy(patch.original,image.at(locations[i]-live+offset,patch.size),patch.size);out.patches.push_back(patch);}
  }
 }
 if(allocate)for(size_t i=0;i<program.unit_count;i++){
  const auto&unit=program.units[i];if(!selected[i]||!unit.shadow||!(ready&unit.group))continue;
  __builtin___clear_cache(reinterpret_cast<char*>(locations[i]),reinterpret_cast<char*>(locations[i]+unit.size));
  uintptr_t begin=locations[i]&~uintptr_t(page-1),end=(locations[i]+unit.size+page-1)&~uintptr_t(page-1);
  if(mprotect(reinterpret_cast<void*>(begin),end-begin,PROT_READ|PROT_EXEC)){ready&=~uint32_t(unit.group);out.diagnostic+="private adapter execute protection failed; ";}
 }
 if(!(ready&HG_PREVIEW_GLASS))ready&=~uint32_t(HG_LARGE_ICON_GLASS|HG_STRETCHED_ICON_GLASS);
 if(!(ready&2u)||!(ready&HG_PREVIEW_GLASS))out.preview_capture_ready=false;
 bool shadow_used=false;for(size_t i=0;i<program.unit_count;i++)if(selected[i]&&program.units[i].shadow&&(ready&program.units[i].group))shadow_used=true;
 if(allocate&&out.shadow&&!shadow_used){munmap(reinterpret_cast<void*>(out.shadow),out.shadow_size);out.shadow=0;out.shadow_size=0;out.adapter_pages.clear();}
 out.patches.erase(std::remove_if(out.patches.begin(),out.patches.end(),[&](const Patch&p){return !(ready&p.group);}),out.patches.end());out.ready=ready;
 out.adapted_widget_paths&=ready;
 if(!error.empty())out.diagnostic+=error;
 return ready!=0;
}
}
