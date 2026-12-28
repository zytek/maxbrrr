// Two streaming buffers. Build as plain C++ with OpenMP or as CUDA with nvcc.
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cstdint>
#include <vector>

#ifdef __CUDACC__
#include <cuda_runtime.h>
static void check(cudaError_t status) {
    if (status != cudaSuccess) {
        std::fprintf(stderr, "%s\n", cudaGetErrorString(status));
        std::exit(2);
    }
}
__global__ void copy_kernel(uint4* dest, const uint4* src, size_t count) {
    size_t i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < count) dest[i] = src[i];
}
#else
#include <omp.h>
#endif

int main(int argc, char** argv) {
    if (argc != 4) return 1;
    const int seconds = std::atoi(argv[1]);
    const size_t bytes = std::atoll(argv[2]) * 1024ULL * 1024ULL;
    const int workers = std::atoi(argv[3]);
    // Generate nonuniform data outside the timed interval.
    std::vector<uint32_t> input(bytes / 4), output(bytes / 4);
    uint32_t state = 1234567;
    for (auto& x : input) {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        x = state;
    }
#ifdef __CUDACC__
    uint4 *src, *dest;
    check(cudaMalloc(&src, bytes));
    check(cudaMalloc(&dest, bytes));
    check(cudaMemcpy(src, input.data(), bytes, cudaMemcpyHostToDevice));
    auto batch = [&]() {
        for (int i = 0; i < 4; ++i)
            copy_kernel<<<bytes / (256 * sizeof(uint4)), 256>>>(dest, src, bytes / sizeof(uint4));
        check(cudaDeviceSynchronize());
    };
#else
    omp_set_dynamic(0);
    omp_set_num_threads(workers);
    auto batch = [&]() {
        #pragma omp parallel
        {
            const size_t n = omp_get_num_threads(), i = omp_get_thread_num();
            if (n != static_cast<size_t>(workers)) std::abort();
            const size_t start = input.size() * i / n, end = input.size() * (i+1) / n;
            for (int j = 0; j < 4; ++j) {
                std::memcpy(output.data()+start, input.data()+start, (end-start)*4);
                #pragma omp barrier
            }
        }
    };
#endif
    using clock = std::chrono::steady_clock;
    auto start = clock::now();
    for (int window = -2; window < seconds; ++window) {
        int copies = 0;
        double elapsed;
        do {
            batch();
            copies += 4;
            elapsed = std::chrono::duration<double>(clock::now()-start).count();
        } while (elapsed < 1.0);
        if (window >= 0) {
            std::printf("%d %.9f\n", copies, elapsed);
            std::fflush(stdout);
        }
        start = clock::now();
    }
#ifdef __CUDACC__
    check(cudaMemcpy(output.data(), dest, bytes, cudaMemcpyDeviceToHost));
    check(cudaFree(src));
    check(cudaFree(dest));
#endif
    return input == output ? 0 : 3;
}
