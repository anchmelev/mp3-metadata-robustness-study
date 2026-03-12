#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#include "mad.h"

struct decoder_context {
    const unsigned char *start;
    unsigned long length;
    unsigned long frames;
    unsigned long samples;
    unsigned long errors;
};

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

static enum mad_flow input_cb(void *data, struct mad_stream *stream)
{
    struct decoder_context *ctx = (struct decoder_context *)data;

    if (ctx->length == 0) {
        return MAD_FLOW_STOP;
    }

    mad_stream_buffer(stream, ctx->start, ctx->length);
    ctx->length = 0;
    return MAD_FLOW_CONTINUE;
}

static enum mad_flow output_cb(void *data, struct mad_header const *header, struct mad_pcm *pcm)
{
    struct decoder_context *ctx = (struct decoder_context *)data;
    (void)header;
    ctx->frames += 1;
    ctx->samples += (unsigned long)(pcm->length * pcm->channels);
    return MAD_FLOW_CONTINUE;
}

static enum mad_flow error_cb(void *data, struct mad_stream *stream, struct mad_frame *frame)
{
    struct decoder_context *ctx = (struct decoder_context *)data;
    (void)frame;
    ctx->errors += 1;
    fprintf(stderr, "libmad error=0x%04x offset=%u %s\n",
            stream->error,
            (unsigned)(stream->this_frame - ctx->start),
            mad_stream_errorstr(stream));
    return MAD_FLOW_CONTINUE;
}

int main(int argc, char **argv)
{
    uint8_t *data;
    size_t size = 0;
    struct decoder_context ctx;
    struct mad_decoder decoder;
    int run_result;

    if (argc != 2) {
        fprintf(stderr, "usage: %s <input.mp3>\n", argv[0]);
        return 2;
    }

    data = read_file(argv[1], &size);
    if (!data) {
        fprintf(stderr, "failed to read %s\n", argv[1]);
        return 2;
    }

    ctx.start = data;
    ctx.length = (unsigned long)size;
    ctx.frames = 0;
    ctx.samples = 0;
    ctx.errors = 0;

    mad_decoder_init(&decoder, &ctx, input_cb, 0, 0, output_cb, error_cb, 0);
    run_result = mad_decoder_run(&decoder, MAD_DECODER_MODE_SYNC);
    mad_decoder_finish(&decoder);

    if (ctx.frames == 0) {
        printf("status=reject frames=%lu samples=%lu errors=%lu run_result=%d\n",
               ctx.frames, ctx.samples, ctx.errors, run_result);
        free(data);
        return 1;
    }

    printf("status=success frames=%lu samples=%lu errors=%lu run_result=%d\n",
           ctx.frames, ctx.samples, ctx.errors, run_result);
    free(data);
    return 0;
}
