// Private pipe for the stock GPUPixel filter. No detector, geometry modification or files.
#import <Foundation/Foundation.h>
#include <cstdio>
#include <cstdlib>
#include <unistd.h>
#include <vector>
#include <gpupixel/gpupixel.h>

using namespace gpupixel;
int main(int argc, char **argv) {
    if (argc != 6) return 2;
    int width = std::atoi(argv[2]);
    if (width < 32 || width > 1024) return 3;
    // The upstream library writes setup logs to stdout. Keep raw pixels on their own FD.
    int raw = dup(STDOUT_FILENO);
    if (raw < 0 || dup2(STDERR_FILENO, STDOUT_FILENO) < 0) return 4;
    auto results = fdopen(raw, "wb");
    if (!results) return 5;
    @autoreleasepool {
        GPUPixel::SetResourcePath(argv[1]);
        auto input = SourceRawData::Create();
        auto filter = BeautyFaceFilter::Create();
        auto sink = SinkRawData::Create();
        if (!input || !filter || !sink) return 6;
        input->AddSink(filter)->AddSink(sink);
        filter->SetBlurAlpha(std::atof(argv[3]));
        filter->SetWhite(std::atof(argv[4]));
        filter->SetSharpen(std::atof(argv[5]));
        std::vector<unsigned char> data(size_t(width) * width * 4);
        while (std::fread(data.data(), 1, data.size(), stdin) == data.size()) {
            @autoreleasepool {
                input->ProcessData(data.data(), width, width, width * 4, GPUPIXEL_FRAME_TYPE_RGBA);
                auto buffer = sink->GetRgbaBuffer();
                if (!buffer || sink->GetWidth()!=width || sink->GetHeight()!=width) return 7;
                if (std::fwrite(buffer, 1, data.size(), results) != data.size()) return 8;
                std::fflush(results);
            }
        }
    }
    std::fclose(results);
    return 0;
}
