/* ROOT.RID conformance cross-check against the Apache-2.0 OpenDroneID core. */
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include "opendroneid.h"
int main(int argc, char **argv) {
    if (argc == 2 && strcmp(argv[1],"--sentinels")==0) {
        ODID_Location_data l; ODID_Location_encoded out; odid_initLocationData(&l); l.TimeStamp=INV_TIMESTAMP;
        if(encodeLocationMessage(&out,&l)!=ODID_SUCCESS) return 2;
        for(size_t i=0;i<sizeof(out);i++) printf("%02x",((unsigned char*)&out)[i]);
        return 0;
    }
    if (argc != 2 || strlen(argv[1]) > 456 || strlen(argv[1]) % 2) return 2;
    unsigned char raw[256] = {0};
    size_t n = strlen(argv[1]) / 2;
    for (size_t i=0; i<n; i++) { unsigned int c; if(sscanf(argv[1]+2*i,"%2x",&c)!=1) return 2; raw[i]=c; }
    ODID_UAS_Data data; odid_initUasData(&data);
    if ((raw[0]>>4)==15 && (n<3 || raw[1]!=25 || n!=3+25*raw[2])) return 2;
    if ((raw[0]>>4)!=15 && n!=25) return 2;
    int rc = decodeOpenDroneID(&data, raw);
    printf("{\"rc\":%d,\"location_valid\":%d,\"latitude\":%.7f,\"longitude\":%.7f,\"speed\":%.2f,\"height\":%.1f,\"heading\":%.1f}",rc,data.LocationValid,data.Location.Latitude,data.Location.Longitude,data.Location.SpeedHorizontal,data.Location.Height,data.Location.Direction);
    return 0;
}
