// Streaming wrapper. Headers are the pinned, unmodified Signalsmith distributions.
#include "stretch/signalsmith-stretch.h"
#include <cstdint>
#include <cstdio>
#include <vector>
#include <array>
#include <algorithm>

int main(int argc, char **){
    int32_t samples=0;
    if (std::fread(&samples,4,1,stdin)!=1 || samples<=0 || samples>48000*24) return 2;
    std::array<std::vector<float>,3> inputs;
    for (auto &a:inputs) {
        a.resize(samples);
        if (std::fread(a.data(),sizeof(float),samples,stdin)!=size_t(samples)) return 3;
    }
    signalsmith::stretch::SignalsmithStretch<float> effect(41);
    effect.presetDefault(2,48000);
    const int latency=effect.inputLatency()+effect.outputLatency();
    std::array<std::vector<float>,2> outputs;
    for(auto& z:outputs) z.resize(samples+latency+512,0);
    for(auto& z:inputs) z.resize(samples+latency+512,0);
    for(int i=0;i<samples+latency;i+=240) {
        int index=std::max(0,i+120-effect.inputLatency());
        effect.setTransposeSemitones(inputs[2][index]*0.01f,8000.0f/48000);
        if(argc>1) effect.setFormantFactor(1.0f,true);
        float *in[]={inputs[0].data()+i,inputs[1].data()+i};
        float *out[]={outputs[0].data()+i,outputs[1].data()+i};
        effect.process(in,240,out,240);
    }
    for(auto& z:outputs)
        if(std::fwrite(z.data()+latency,sizeof(float),samples,stdout)!=size_t(samples)) return 4;
    return 0;
}
