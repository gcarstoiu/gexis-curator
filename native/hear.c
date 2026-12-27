/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * curator-hear FILE...: decodes each file from beginning to end, past what can't be decoded as players
 * do, and says where nothing came of it, as one line of JSON for each file:
 *
 *   {"opened": true, "length": 201.5, "end": 201.5, "gaps": [[3.25, 0.093, -14.2], ...],
 *    "more": 0, "lost": 0.37, "longest": 0.093, "errors": 4, "peak": 0.98, "loud": -13.1}
 *
 * gaps: when, for how long, and how loud the music is around it (dB below full scale), the
 * first MOST of them; more: how many weren't listed. A frame that fails its own checksum, as a
 * FLAC's or WavPack's, counts as not decoded. It links the FFmpeg libraries that fpcalc brings.
 */
#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>
#include <libavutil/avutil.h>
#include <libavutil/channel_layout.h>
#include <libavutil/opt.h>
#include <libavutil/samplefmt.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#define MOST 400       /* gaps listed */
#define SHORT 0.004    /* seconds: less between two frames is how a file counts its time */
#define VORBIS 0.05    /* as Vorbis does by up to this, as its blocks change their length */
#define WINDOW 0.05    /* seconds of which the loudness is kept */
#define AROUND 4       /* windows listened to on each side of a gap */
#define REFUSALS 5000  /* errors in a row after which the rest is given up */

struct heard {
    double at[MOST], took[MOST];
    int listed, more, errors;
    double lost, longest, end, peak;
    double *sum;       /* of squares, by window */
    double *count;
    size_t windows;
};

static double value(const uint8_t *data, enum AVSampleFormat sort, int n)
{
    switch (sort) {
    case AV_SAMPLE_FMT_U8: return (data[n] - 128) / 128.0;
    case AV_SAMPLE_FMT_S16: return ((const int16_t *)data)[n] / 32768.0;
    case AV_SAMPLE_FMT_S32: return ((const int32_t *)data)[n] / 2147483648.0;
    case AV_SAMPLE_FMT_S64: return ((const int64_t *)data)[n] / 9223372036854775808.0;
    case AV_SAMPLE_FMT_FLT: return ((const float *)data)[n];
    case AV_SAMPLE_FMT_DBL: return ((const double *)data)[n];
    default: return 0;
    }
}

/* The loudness of a frame, kept by when it is. */
static int listen(struct heard *h, const AVFrame *f, double at)
{
    enum AVSampleFormat sort = av_get_packed_sample_fmt(f->format);
    int channels = f->ch_layout.nb_channels, planar = av_sample_fmt_is_planar(f->format);
    size_t last = (size_t)((at + (double)f->nb_samples / f->sample_rate) / WINDOW) + 1;
    if (last >= h->windows) {
        size_t more = last * 2 + 1024;
        double *sum = realloc(h->sum, more * sizeof *sum), *count;
        if (!sum) return -1;
        h->sum = sum;
        count = realloc(h->count, more * sizeof *count);
        if (!count) return -1;
        h->count = count;
        for (size_t n = h->windows; n < more; n++) sum[n] = count[n] = 0;
        h->windows = more;
    }
    for (int c = 0; c < channels; c++)
        for (int n = 0; n < f->nb_samples; n++) {
            double v = planar ? value(f->extended_data[c], sort, n)
                              : value(f->extended_data[0], sort, n * channels + c);
            size_t window = (size_t)((at + (double)n / f->sample_rate) / WINDOW);
            if (!isfinite(v)) continue;
            if (fabs(v) > h->peak) h->peak = fabs(v);
            h->sum[window] += v * v;
            h->count[window] += 1;
        }
    return 0;
}

static void gap(struct heard *h, double at, double took)
{
    h->lost += took;
    if (took > h->longest) h->longest = took;
    /* One frame after another that is lost is one place. */
    if (h->listed && fabs(h->at[h->listed - 1] + h->took[h->listed - 1] - at) < 0.02) {
        h->took[h->listed - 1] += took;
        if (h->took[h->listed - 1] > h->longest) h->longest = h->took[h->listed - 1];
    } else if (h->listed < MOST) {
        h->at[h->listed] = at;
        h->took[h->listed++] = took;
    } else h->more++;
}

/* A gap before the first sound, put before the others. */
static void before(struct heard *h, double took)
{
    int last = h->listed < MOST ? h->listed : MOST - 1;
    h->lost += took;
    if (took > h->longest) h->longest = took;
    if (h->listed == MOST) h->more++;
    for (int n = last; n > 0; n--) {
        h->at[n] = h->at[n - 1];
        h->took[n] = h->took[n - 1];
    }
    h->at[0] = 0;
    h->took[0] = took;
    h->listed = last + 1;
}

static double level(double sum, double count)
{
    return count > 0 && sum > 0 ? 10 * log10(sum / count) : -120;
}

static double around(const struct heard *h, double at, double took)
{
    double sum = 0, count = 0;
    long first = (long)(at / WINDOW) - AROUND, last = (long)((at + took) / WINDOW) + AROUND;
    for (long n = first < 0 ? 0 : first; n <= last && n < (long)h->windows; n++) {
        sum += h->sum[n];
        count += h->count[n];
    }
    return level(sum, count);
}

static int one(const char *path)
{
    AVFormatContext *box = NULL;
    AVCodecContext *how = NULL;
    const AVCodec *codec = NULL;
    AVPacket *packet = av_packet_alloc();
    AVFrame *frame = av_frame_alloc();
    struct heard h = {0};
    double length = 0, now = 0, start = 0, first = 0, sum = 0, count = 0, least = SHORT;
    int stream = -1, begun = 0, opened = 0, in_a_row = 0, done = 0;

    if (!packet || !frame) return -1;
    if (avformat_open_input(&box, path, NULL, NULL) < 0) goto said;
    if (avformat_find_stream_info(box, NULL) < 0) goto said;
    stream = av_find_best_stream(box, AVMEDIA_TYPE_AUDIO, -1, -1, &codec, 0);
    if (stream < 0 || !codec || !(how = avcodec_alloc_context3(codec))) goto said;
    if (avcodec_parameters_to_context(how, box->streams[stream]->codecpar) < 0) goto said;
    how->pkt_timebase = box->streams[stream]->time_base;
    how->err_recognition = AV_EF_CRCCHECK | AV_EF_EXPLODE;
    how->thread_count = 1;
    if (avcodec_open2(how, codec, NULL) < 0) goto said;
    for (unsigned n = 0; n < box->nb_streams; n++)
        if ((int)n != stream) box->streams[n]->discard = AVDISCARD_ALL;
    if (box->streams[stream]->duration != AV_NOPTS_VALUE)
        length = box->streams[stream]->duration * av_q2d(box->streams[stream]->time_base);
    else if (box->duration != AV_NOPTS_VALUE) length = (double)box->duration / AV_TIME_BASE;

    if (codec->id == AV_CODEC_ID_VORBIS) least = VORBIS;
    while (!done) {
        int got = av_read_frame(box, packet);
        if (got == AVERROR_EOF) {
            avcodec_send_packet(how, NULL);
            done = 1;
        } else if (got < 0) {
            h.errors++;
            if (++in_a_row > REFUSALS || (box->pb && avio_feof(box->pb))) done = 1;
            if (!done) continue;
            avcodec_send_packet(how, NULL);
        } else {
            if (packet->stream_index != stream) {
                av_packet_unref(packet);
                continue;
            }
            if (avcodec_send_packet(how, packet) < 0) h.errors++;
            av_packet_unref(packet);
        }
        while ((got = avcodec_receive_frame(how, frame)) != AVERROR(EAGAIN) && got != AVERROR_EOF) {
            double at = now;
            if (got < 0) {
                h.errors++;
                if (++in_a_row > REFUSALS) break;
                continue;
            }
            in_a_row = 0;
            if (frame->nb_samples <= 0 || frame->sample_rate <= 0) continue;
            if (frame->pts != AV_NOPTS_VALUE)
                at = frame->pts * av_q2d(box->streams[stream]->time_base) - start;
            if (!begun) {
                /* A decoder's own delay is no gap. One that came to nothing before is, unless the
                 * file is then longer than it says: that was no music, but something before it. */
                if (frame->pts != AV_NOPTS_VALUE && box->streams[stream]->start_time != AV_NOPTS_VALUE)
                    start = box->streams[stream]->start_time * av_q2d(box->streams[stream]->time_base);
                at -= start;
                if (h.errors && at > SHORT) first = at;
                else start += at, at = 0;
                now = at;
                begun = 1;
            }
            if (at < 0) at = 0;
            if (at - now > least) gap(&h, now, at - now);
            if (listen(&h, frame, at) < 0) return -1;
            if (at + (double)frame->nb_samples / frame->sample_rate > now)
                now = at + (double)frame->nb_samples / frame->sample_rate;
        }
    }
    opened = begun;
    h.end = now;
    if (first > 0 && (length <= 0 || now <= length + first / 2)) before(&h, first);
said:
    printf("{\"opened\": %s, \"length\": %.3f, \"end\": %.3f, \"gaps\": [", opened ? "true" : "false", length, h.end);
    for (int n = 0; n < h.listed; n++)
        printf("%s[%.3f, %.3f, %.1f]", n ? ", " : "", h.at[n], h.took[n], around(&h, h.at[n], h.took[n]));
    for (size_t n = 0; n < h.windows; n++) {
        sum += h.sum[n];
        count += h.count[n];
    }
    printf("], \"more\": %d, \"lost\": %.3f, \"longest\": %.3f, \"errors\": %d, \"peak\": %.3f, \"loud\": %.1f}\n",
           h.more, h.lost, h.longest, h.errors, h.peak, level(sum, count));
    fflush(stdout);
    free(h.sum);
    free(h.count);
    av_frame_free(&frame);
    av_packet_free(&packet);
    avcodec_free_context(&how);
    avformat_close_input(&box);
    return 0;
}

int main(int count, char **paths)
{
    if (count < 2) {
        fprintf(stderr, "curator-hear FILE...\n");
        return 2;
    }
    av_log_set_level(AV_LOG_QUIET);
    for (int n = 1; n < count; n++)
        if (one(paths[n]) < 0) return 1;
    return 0;
}
