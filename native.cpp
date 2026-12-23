#include <cstdint>
#include <cstddef>
#include <vector>
#include <cmath>
#include <algorithm>
#ifdef __ARM_NEON
#include <arm_neon.h>
#endif

// Row-wise symmetric activation quantization; transposed weights are contiguous.
extern "C" void project(const float *x, const int8_t *weights, float *out,
                        size_t rows, size_t width, size_t cols, float scale) {
    static thread_local std::vector<int8_t> q;
    q.resize(width);
    for (size_t i=0; i<rows; ++i, x+=width) {
        float peak=0;
        for (size_t k=0;k<width;++k) peak=std::max(peak,std::abs(x[k]));
        bool finite=std::isfinite(scale);
        for(size_t k=0;k<width;++k) finite=finite && std::isfinite(x[k]);
        if(!finite){
            std::fill(out+i*cols,out+(i+1)*cols,NAN);
            continue;
        }
        float step=peak/127.f;
        for (size_t k=0;k<width;++k)
            q[k]=step ? static_cast<int8_t>(std::clamp(std::nearbyint(x[k]/step),-127.f,127.f)) : 0;
        const auto* activation=q.data();
#ifdef _OPENMP
#pragma omp parallel for schedule(static) if(width*cols >= 262144)
#endif
        for (size_t j=0;j<cols;++j) {
            const int8_t *w=weights+j*width;
            int32_t sum=0;
            size_t k=0;
#ifdef __ARM_NEON
            int32x4_t acc=vdupq_n_s32(0);
#ifdef __ARM_FEATURE_DOTPROD
            // Compilers targeting Pi 5 (Cortex-A76) can use signed byte dots.
            for (;k+16<=width;k+=16)
                acc=vdotq_s32(acc,vld1q_s8(activation+k),vld1q_s8(w+k));
#endif
            for (;k+8<=width;k+=8)
                acc=vpadalq_s16(acc,vmull_s8(vld1_s8(activation+k),vld1_s8(w+k)));
            int32_t parts[4];
            vst1q_s32(parts,acc);
            for (auto part:parts) sum+=part;
#endif
            for (;k<width;++k) sum+=activation[k]*w[k];
            out[i*cols+j]=sum*step*scale;
        }
    }
}

// Causal grouped-query attention. Only one score row is live at a time.
extern "C" void attend(const float *q, const float *k, const float *v, float *out,
                       size_t rows, size_t n, size_t heads, size_t kv, size_t dim) {
    static thread_local std::vector<float> scores;
    scores.resize(n);
    const float scale = 1.f / std::sqrt(float(dim));
    for (size_t t=0; t<rows; ++t) {
        const size_t end = n-rows+t+1;
        for (size_t h=0; h<heads; ++h, q+=dim, out+=dim) {
            const size_t group = h/(heads/kv);
            float peak = -INFINITY;
            for (size_t i=0; i<end; ++i) {
                const float *key = k+(i*kv+group)*dim;
                float dot = 0;
                for (size_t j=0; j<dim; ++j) dot += q[j]*key[j];
                scores[i] = dot*scale;
                peak = std::max(peak,scores[i]);
            }
            std::fill(out,out+dim,0.f);
            float total = 0;
            for (size_t i=0; i<end; ++i) {
                float p = std::exp(scores[i]-peak);
                total += p;
                const float *value = v+(i*kv+group)*dim;
                for (size_t j=0; j<dim; ++j) out[j] += p*value[j];
            }
            for (size_t j=0; j<dim; ++j) out[j] /= total;
        }
    }
}
