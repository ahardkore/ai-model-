// Standalone Grove decoder. Build with native.cpp on little-endian Linux or Windows.
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstdint>
#include <cstring>
#ifdef _WIN32
#include <fcntl.h>  // _O_BINARY
#include <io.h>
#include <windows.h>
#else
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#endif
#include <iostream>
#include <random>
#include <string>
#include <unordered_map>
#include <vector>
#ifdef _OPENMP
#include <omp.h>
#endif
using namespace std;
using Vec = vector<float>;
extern "C" void project(const float*,const int8_t*,float*,size_t,size_t,size_t,float);
extern "C" void attend(const float*,const float*,const float*,float*,size_t,size_t,size_t,size_t,size_t);

struct Reader {
    const int8_t* mapping;
    size_t length, remaining;
#ifdef _WIN32
    HANDLE file=INVALID_HANDLE_VALUE, section=nullptr;
    void release(){
        if(mapping) UnmapViewOfFile(const_cast<int8_t*>(mapping));
        if(section) CloseHandle(section);
        if(file!=INVALID_HANDLE_VALUE) CloseHandle(file);
        mapping=nullptr; section=nullptr; file=INVALID_HANDLE_VALUE; length=remaining=0;
    }
    explicit Reader(const char* path) {
        // argv arrives in the process code page; widen it so non-ASCII profile
        // paths (%LOCALAPPDATA% of a non-ASCII user name) still open.
        int wide=MultiByteToWideChar(CP_ACP,0,path,-1,nullptr,0);
        if(wide<=0) throw runtime_error("Cannot open model");
        wstring name(size_t(wide),L'\0');
        if(MultiByteToWideChar(CP_ACP,0,path,-1,name.data(),wide)<=0) throw runtime_error("Cannot open model");
        file=CreateFileW(name.c_str(),GENERIC_READ,FILE_SHARE_READ,nullptr,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,nullptr);
        if(file==INVALID_HANDLE_VALUE) throw runtime_error("Cannot open model");
        LARGE_INTEGER size{};
        if(!GetFileSizeEx(file,&size) || size.QuadPart<=0 || uint64_t(size.QuadPart)>uint64_t(SIZE_MAX)){
            release(); throw runtime_error("Invalid file");
        }
        remaining=length=size_t(size.QuadPart);
        section=CreateFileMappingW(file,nullptr,PAGE_READONLY,0,0,nullptr);
        if(!section){release(); throw runtime_error("Cannot map model");}
        void* ptr=MapViewOfFile(section,FILE_MAP_READ,0,0,0);
        if(!ptr){release(); throw runtime_error("Cannot map model");}
        mapping=static_cast<const int8_t*>(ptr);
    }
#else
    explicit Reader(const char* path) {
        int fd=open(path,O_RDONLY);
        if(fd<0) throw runtime_error("Cannot open model");
        struct stat st{};
        if(fstat(fd,&st) || st.st_size<=0){close(fd); throw runtime_error("Invalid file");}
        remaining=length=st.st_size;
        void* ptr=mmap(nullptr,length,PROT_READ,MAP_PRIVATE,fd,0);
        close(fd);
        if(ptr==MAP_FAILED) throw runtime_error("Cannot map model");
        mapping=static_cast<const int8_t*>(ptr);
    }
    void release(){munmap(const_cast<int8_t*>(mapping),length);}
#endif
    Reader(const Reader&)=delete;
    Reader& operator=(const Reader&)=delete;
    ~Reader(){release();}
    const int8_t* take(size_t bytes){
        if(bytes>remaining) throw runtime_error("Truncated model");
        auto start=mapping+(length-remaining);
        remaining-=bytes;
        return start;
    }
    template<class T> void read(T* dst, size_t count) {
        if(count>remaining/sizeof(T)) throw runtime_error("Truncated model");
        if(count) memcpy(dst,take(count*sizeof(T)),count*sizeof(T));
    }
    template<class T> T scalar() { T x; read(&x,1); return x; }
    size_t number(){return scalar<uint32_t>();}
    string text(size_t n){
        if(n>remaining) throw runtime_error("Invalid token");
        string s(n,' '); read(s.data(),n); return s;
    }
    template<class T> vector<T> array(size_t n){
        if(n>remaining/sizeof(T)) throw runtime_error("Invalid matrix");
        vector<T> data(n); read(data.data(),n); return data;
    }
};
struct Matrix {
    float scale;
    size_t in,out;
    const int8_t* weights; // borrows the immutable mapping owned by Reader
    Vec scales;
    vector<int8_t> expanded; // INT4 weights decoded once, at load
    Matrix(Reader& r,size_t i,size_t o,bool compact):scale(0),in(i),out(o),weights(nullptr){
        // Validate dimensions in 64-bit arithmetic so 32-bit ARMv6 (Pi Zero W)
        // can load small models without silently overflowing size_t products.
        if(uint64_t(i)*o>uint64_t(SIZE_MAX)/sizeof(float)) throw runtime_error("Matrix too large for this runtime");
        if(compact){
            if(i%32) throw runtime_error("Bad INT4 width");
            scales=r.array<float>(i*o/32);
            const int8_t* packed=r.take(i*o/2);
            // Decode the nibbles once instead of on every multiply. The codes are
            // the same small integers (-7..8), so the arithmetic is unchanged;
            // only the per-weight shift and mask in the inner loop disappear.
            expanded.resize(i*o);
            for(size_t n=0;n<i*o;n+=2){
                int code=uint8_t(packed[n/2]);
                expanded[n]=int8_t((code&15)-7);
                expanded[n+1]=int8_t((code>>4)-7);
            }
        }else{
            scale=r.scalar<float>(); weights=r.take(i*o);
        }
    }
    void apply(const Vec& x,float* y) const {
        if(expanded.empty()) return project(x.data(),weights,y,1,in,out,scale);
        const int8_t* w=expanded.data();
        size_t block=0;
        for(size_t row=0;row<out;row++){
            float total=0;
            for(size_t k=0;k<in;k+=32){
                float sum=0;
                // Same pairs and same accumulation order as the packed loop, so
                // the float result is bit-identical to the nibble decoding above.
                for(size_t j=k;j<k+32;j+=2) sum+=x[j]*w[j]+x[j+1]*w[j+1];
                total+=scales[block++]*sum;
            }
            w+=in;
            y[row]=total;
        }
    }
};
// 10000^(-j/dim) depends only on the head width, never on the token, so the
// table is built once per model instead of once per token per layer.
vector<double> rope_frequencies(size_t dim){
    vector<double> table(dim,0.0);
    for(size_t j=0;j<dim;j+=2) table[j]=pow(10000.,-double(j)/dim);
    return table;
}
void rotate_heads(float* x,size_t size,size_t dim,size_t pos,const vector<double>& frequencies){
    for(size_t j=0;j<dim;j+=2){
        double angle=pos*frequencies[j];
        float c=cos(angle),s=sin(angle);
        for(size_t i=j;i<size;i+=dim){
            float a=x[i],b=x[i+1]; x[i]=a*c-b*s; x[i+1]=a*s+b*c;
        }
    }
}
struct Layer {
    vector<Matrix> m;
    Vec k,v;
};
// Byte models can stop mid-codepoint or predict invalid byte sequences.
string valid_utf8(const string& input){
    string result;
    for(size_t i=0;i<input.size();){
        unsigned char c=input[i];
        size_t len=c<128?1:c>=194 && c<=223?2:c>=224 && c<=239?3:c>=240 && c<=244?4:0;
        size_t valid=1;
        while(valid<len && i+valid<input.size()){
            unsigned char b=input[i+valid];
            if((b&192)!=128 || (valid==1 && ((c==224 && b<160) || (c==237 && b>=160) ||
                (c==240 && b<144) || (c==244 && b>=144)))) break;
            ++valid;
        }
        if(valid==len) result.append(input,i,len);
        else result+="\xef\xbf\xbd";
        i+=valid;
    }
    return result;
}
int main(int argc,char** argv) try {
#ifdef _WIN32
    // The worker protocol is length-prefixed bytes: CRLF translation would
    // corrupt both the frames and the decoded text.
    _setmode(_fileno(stdout),_O_BINARY);
    _setmode(_fileno(stdin),_O_BINARY);
#endif
    if(argc<3 || argc>5) throw runtime_error("Usage: grove model.grove prompt [tokens=120] [temperature=0]");
    int count=argc>3?stoi(argv[3]):120;
    float temp=argc>4?stof(argv[4]):0;
    if(count<0 || !isfinite(temp) || temp<0) throw runtime_error("Invalid decoding settings");
#ifdef _OPENMP
    // The owner's thread budget (GROVE_INFERENCE_THREADS, applied by
    // cpu_policy/pi_zero/low_power) also bounds the native decoder. Without a
    // value the OpenMP default applies. Thread count cannot change the output:
    // every output element is accumulated by exactly one thread.
    if(const char* budget=getenv("GROVE_INFERENCE_THREADS")){
        int value=atoi(budget);
        if(value>=1 && value<=64) omp_set_num_threads(std::min(value,omp_get_max_threads()));
    }
#endif
    Reader r(argv[1]);
    string version=r.text(8);
    bool compact=version=="GROVEC04";
    bool chat=compact || version=="GROVEC01", bytes=chat || version=="GROVEB01";
    if(!bytes && version!="GROVE001") throw runtime_error("Wrong model format");
    size_t vocab=r.number(), d=r.number(), heads=r.number(), kv=r.number(), layers=r.number();
    size_t context=r.number(), modern=r.number(), rope=r.number(), merges=r.number();
    if(!d || d>65535 || !heads || d%heads || !kv || heads%kv || !context || !layers ||
       merges>=vocab || vocab>r.remaining/4 || (rope && (d/heads)%2)) throw runtime_error("Invalid model dimensions");
    if(bytes && vocab-merges!=(chat?259u:256u)) throw runtime_error("Invalid byte alphabet");
    // Past the window the decoder used to renumber positions and re-encode every
    // live position for each new token, which costs O(context) work per token
    // (40-230x slower than steady state here). RoPE scores depend only on the
    // offset between two positions, so keeping absolute positions in a ring
    // yields the same attention with O(1) work per token. GROVE_ROLLING=0
    // restores the old renumber-and-re-encode path.
    const char* rolling_mode=getenv("GROVE_ROLLING");
    const bool rolling=rope && !(rolling_mode && string(rolling_mode)=="0");
    size_t dim=d/heads, kd=kv*dim;
    const vector<double> frequencies=rope?rope_frequencies(dim):vector<double>();
    // Reject multiplication overflow before any allocation or file slicing.
    // All checks use 64-bit arithmetic so the same model is accepted or
    // rejected identically on 32-bit ARMv6 (Pi Zero W) and 64-bit hosts.
    const uint64_t maximum=uint64_t(SIZE_MAX)/sizeof(float);
    if(context>maximum/d || uint64_t(context)*kd>maximum || vocab>maximum/d ||
       layers>r.remaining) throw runtime_error("Model allocation dimensions overflow or exceed file contents");
    unordered_map<string,size_t> index;
    vector<string> tokens;
    for(size_t i=0;i<vocab;i++){
        tokens.push_back(r.text(r.number()));
        if(i<vocab-merges) index[tokens.back()]=i;
    }
    vector<pair<size_t,size_t>> pairs;
    for(size_t i=0;i<merges;i++){
        auto a=r.number(), b=r.number();
        pairs.emplace_back(a,b);
    }
    auto encode = [&](const string& prompt){
    vector<size_t> ids;
    if(bytes){
        bool wrap=chat && (prompt.empty() || prompt.back()!=30);
        if(wrap) ids.push_back(256);
        for(unsigned char c:prompt) ids.push_back(chat && c>=29 && c<=31 ? 256+c-29 : c);
        if(wrap) ids.push_back(257);
    } else for(size_t i=0;i<prompt.size();){
        size_t end=i+1;
        while(end<prompt.size() && (prompt[end]&0xc0)==0x80) ++end;
        auto it=index.find(prompt.substr(i,end-i));
        if(it==index.end()) throw runtime_error("Prompt contains a character outside training vocabulary");
        ids.push_back(it->second); i=end;
    }
    if(ids.empty()) throw runtime_error("Empty prompt");
    for(size_t i=vocab-merges;i<vocab;i++){
        auto [a,b]=pairs[i-vocab+merges]; vector<size_t> next;
        for(size_t j=0;j<ids.size();j++){
            if(ids[j]==a && j+1<ids.size() && ids[j+1]==b){next.push_back(i);j++;}
            else next.push_back(ids[j]);
        }
        ids.swap(next);
    }
    if(!rolling && ids.size()>context) ids.erase(ids.begin(),ids.end()-context);
    return ids;
    };
    auto embedding=r.array<float>(vocab*d), position=r.array<float>(rope?0:context*d);
    vector<Layer> blocks;
    for(size_t i=0;i<layers;i++){
        blocks.emplace_back(); auto& l=blocks.back();
        for(size_t cols:{d,kd,kd,2*d}) l.m.emplace_back(r,d,cols,compact);
        l.m.emplace_back(r,2*d,d,compact);
        if(modern) l.m.emplace_back(r,d,2*d,compact);
        // Allocate K/V lazily from the live token count, not a file-supplied
        // maximum context (RoPE models need not store positional weights).
    }
    Matrix output(r,d,vocab,compact);
    Vec x(d),q(d),h(d),f(2*d),up(2*d),logits(vocab);
    mt19937 rng(random_device{}());
    const bool stats=string(argv[2])=="--worker" && getenv("GROVE_TOKEN_STATS") && temp==0;
    double probability=0;
    auto complete = [&](const string& prompt){
    auto ids=encode(prompt);
    size_t cached=0, absolute=0;
    string answer;
    double nll=0; size_t produced=0;
    for(int step=0;step<count;step++){
        for(size_t pos=cached;pos<ids.size();pos++){
            // Rolling attention is invariant to the physical ordering of K/V
            // pairs. Rotate at absolute positions but overwrite the oldest slot.
            size_t tick=rolling?absolute++:pos;
            size_t slot=tick%context;
            size_t live=min(context,tick+1);
            for(size_t i=0;i<d;i++) x[i]=embedding[ids[pos]*d+i]+(rope?0:position[pos*d+i]);
            for(auto& l:blocks){
                if(modern || layers>1){
                    float mean=0,sq=0;
                    if(!modern){for(float a:x) mean+=a; mean/=d;}
                    for(float& a:x){a-=mean;sq+=a*a;}
                    float inv=1.f/sqrt(sq/d+1e-5f);
                    for(float& a:x) a*=inv;
                }
                if(l.k.size()<live*kd){
                    l.k.resize(live*kd); l.v.resize(live*kd);
                }
                float* key=l.k.data()+slot*kd;
                l.m[1].apply(x,key); l.m[2].apply(x,l.v.data()+slot*kd);
                if(rope) rotate_heads(key,kd,dim,tick,frequencies);
                // During a window rebuild only the final query of the last
                // block contributes to logits. Earlier positions need K/V only.
                if(&l==&blocks.back() && pos+1<ids.size()) continue;
                l.m[0].apply(x,q.data());
                if(rope) rotate_heads(q.data(),d,dim,tick,frequencies);
                attend(q.data(),l.k.data(),l.v.data(),h.data(),1,live,heads,kv,dim);
                for(size_t i=0;i<d;i++) h[i]+=x[i];
                l.m[3].apply(h,f.data());
                if(modern) l.m[5].apply(h,up.data());
                for(size_t i=0;i<2*d;i++) f[i]=modern?up[i]*f[i]*(.5f+.5f*tanh(.5f*f[i])):tanh(f[i]);
                l.m[4].apply(f,x.data());
                for(size_t i=0;i<d;i++) x[i]+=h[i];
            }
        }
        output.apply(x,logits.data());
        auto best=max_element(logits.begin(),logits.end());
        size_t token=best-logits.begin();
        if(temp>0){
            float peak=*best;
            for(float& a:logits) a=exp((a-peak)/temp);
            token=discrete_distribution<size_t>(logits.begin(),logits.end())(rng);
        }
        if(chat && token>=256 && token<=258) break;
        if(stats){
            double sum=0;
            for(float logit:logits) sum+=exp(double(logit)-*best);
            nll+=log(sum); ++produced;
        }
        answer+=tokens[token];
        if(rolling){
            ids.assign(1,token);
            cached=0;
        }else{
            cached=ids.size(); ids.push_back(token);
            if(ids.size()>context){ids.erase(ids.begin());cached=0;}
        }
    }
    probability=produced?exp(-nll/produced):-1;
    return bytes?valid_utf8(answer):answer;
    };
    if(string(argv[2])=="--worker"){
        // Length-prefixed UTF-8 frames preserve newlines and embedded NULs.
        auto send=[](const string& text){
            uint32_t size=text.size();
            cout.write(reinterpret_cast<const char*>(&size),4);
            cout.write(text.data(),text.size()).flush();
        };
        string alphabet;
        for(size_t i=0;i<vocab-merges;i++) alphabet+=tokens[i];
        send(bytes?(chat?"\0chat"s:"\0byte"s):alphabet);
        uint32_t size;
        while(cin.read(reinterpret_cast<char*>(&size),4)){
            if(size > 16u*1024u*1024u) throw runtime_error("Native worker request exceeds frame limit");
            string prompt(size,' ');
            if(!cin.read(prompt.data(),size)) break;
            try {
                auto answer=complete(prompt);
                send(stats?"="+to_string(probability)+"\n"+answer:"+"+answer);
            }
            catch(const runtime_error& e){send(string("-")+e.what());}
        }
    } else {
        auto answer=complete(argv[2]);
        cout<<argv[2]<<answer<<'\n';
    }
} catch(const exception& error){cerr<<error.what()<<'\n';return 1;}
