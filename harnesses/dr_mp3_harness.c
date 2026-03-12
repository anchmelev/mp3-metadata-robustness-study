#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define DR_MP3_IMPLEMENTATION
#include "../third_party/dr_libs/dr_mp3.h"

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
    drmp3_config config;
    drmp3_uint64 total_frames = 0;
    drmp3_int16 *pcm;

    if (argc != 2) {
        fprintf(stderr, "usage: %s <input.mp3>\n", argv[0]);
        return 2;
    }

    data = read_file(argv[1], &size);
    if (!data) {
        fprintf(stderr, "failed to read %s\n", argv[1]);
        return 2;
    }

    pcm = drmp3_open_memory_and_read_pcm_frames_s16(data, size, &config, &total_frames, NULL);
    if (!pcm) {
        printf("status=reject frames=%llu sample_rate=0 channels=0\n",
               (unsigned long long)total_frames);
        free(data);
        return 1;
    }

    printf("status=success frames=%llu sample_rate=%u channels=%u\n",
           (unsigned long long)total_frames,
           config.sampleRate,
           config.channels);

    drmp3_free(pcm, NULL);
    free(data);
    return 0;
}
