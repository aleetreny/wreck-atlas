// H3 C API supplied by the pinned Python wheel. No external process reads the grids.
// latLngToCell uses radians. We count ALL pixel centres including dry terrain.
#include "h3api.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <unordered_map>

using Index = decltype(&latLngToCell);
using Moments = std::array<double, 28>; // matches COLUMNS in native_grid.py
using Map = std::unordered_map<H3Index, Moments>;

extern "C" int aggregate(Index index, int rows, int cols, const double *lat,
        const double *lng, const uint8_t *wet, const int16_t *z,
        const int16_t *tid, const int16_t *old, const float *slope,
        const float *rough, int capacity, uint64_t *cells, double *out) {
    Map maps[2];
    for (int j=0; j<rows; ++j) {
        const double w = std::cos(lat[j]); // spherical pixel area up to a constant
        if (!(w>0)) return -1;
        for (int i=0; i<cols; ++i) {
            LatLng centre{lat[j],lng[i]};
            const int n = j*cols+i;
            for (int r=0; r<2; ++r) {
                H3Index key;
                if (index(&centre, 4+r, &key) != E_SUCCESS) return -2;
                auto &a = maps[r][key];
                a[0] += w;
                a[1]++;
                if (!wet[n]) continue;
                const double d = -double(z[n]);
                if (a[2]==0 || d<a[6]) a[6]=d;
                a[2]+=w;
                a[3]++;
                a[4]+=w*d;
                a[5]+=w*d*d;
                a[7]=std::max(a[7],d);
                a[8]+=w*slope[n];
                a[9]=std::max(a[9],double(slope[n]));
                a[10]+=w*rough[(j/12)*(cols/12)+i/12];
                if (d<=20) a[11]+=w;
                a[d<=40 ? 12 : d<=100 ? 13 : d<=200 ? 14 : 15]+=w;
                const int t = tid[n], u = old[n];
                const bool direct = t>=10 && t<=17, prior = u>=10 && u<=17;
                if (direct) a[16]+=w;
                if (t==11) a[17]+=w;
                if (t==10) a[18]+=w;
                if (t==14) a[19]+=w;
                if (t==15 || t==16) a[20]+=w;
                if (t>=40 && t<=48) a[21]+=w;
                if (t>=70 && t<=72) a[22]+=w;
                if (prior) a[23]+=w;
                if (u==11) a[24]+=w;
                if (u>=40 && u<=48) a[25]+=w;
                if (direct && !prior) a[26]+=w;
                if (t==11 && u!=11) a[27]+=w;
            }
        }
    }
    int count=0;
    for (const auto &group: maps) {
        for (const auto &[key,stats]: group) {
            if (count>=capacity) return -3;
            cells[count]=key;
            std::copy(stats.begin(), stats.end(), out + count*stats.size());
            ++count;
        }
    }
    return count;
}
