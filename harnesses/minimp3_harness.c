#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define MINIMP3_IMPLEMENTATION
#include "../third_party/minimp3/minimp3_ex.h"

static uint8_t *read_file(const char *path, size_t *size_out)
{
    FILE *fp = fopen(path, "rb");
    long length;
    uint8_t *buffer;

    if (!fp) {
        return NULL;
    }

    if (fseek(fp, 0, SEEK_END) != 0) {
        fclose(fp);
        return NULL;
    }

    length = ftell(fp);
    if (length < 0) {
        fclose(fp);
        return NULL;
    }

    if (fseek(fp, 0, SEEK_SET) != 0) {
        fclose(fp);
        return NULL;
    }

    buffer = (uint8_t *)malloc((size_t)length);
    if (!buffer) {
        fclose(fp);
        return NULL;
    }

    if (fread(buffer, 1, (size_t)length, fp) != (size_t)length) {
        free(buffer);
        fclose(fp);
        return NULL;
    }

    fclose(fp);
    *size_out = (size_t)length;
    return buffer;
}

int main(int argc, char **argv)
{
    uint8_t *data;
    size_t size = 0;
    mp3dec_t dec;
    mp3dec_file_info_t info = {0};
    int ret;

    if (argc != 2) {
        fprintf(stderr, "usage: %s <input.mp3>\n", argv[0]);
        return 2;
    }

    data = read_file(argv[1], &size);
    if (!data) {
        fprintf(stderr, "failed to read %s\n", argv[1]);
        return 2;
    }

    mp3dec_init(&dec);
    ret = mp3dec_load_buf(&dec, data, size, &info, NULL, NULL);
    if (ret != 0) {
        printf("status=reject ret=%d samples=%zu hz=%d channels=%d\n",
               ret, info.samples, info.hz, info.channels);
        free(info.buffer);
        free(data);
        return 1;
    }

    printf("status=success samples=%zu hz=%d channels=%d avg_bitrate_kbps=%d\n",
           info.samples, info.hz, info.channels, info.avg_bitrate_kbps);

    free(info.buffer);
    free(data);
    return 0;
}
