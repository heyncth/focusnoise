#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <math.h>
#include <string.h>

#define VOICE_COUNT 7
#define TWO_PI (2.0 * 3.14159265358979323846)

enum {
    VOICE_WHITE = 0,
    VOICE_PINK = 1,
    VOICE_BROWN = 2,
    VOICE_RAIN = 3,
    VOICE_OCEAN = 4,
    VOICE_WIND = 5,
    VOICE_FAN = 6
};

typedef struct {
    double b0, b1, b2, a1, a2;
} Coeffs;

typedef struct {
    double z1, z2;
    Coeffs c;
} Biquad;

typedef struct {
    int enabled;
    double b0, b1, b2, b3, b4, b5, b6;
    double brown_state;
    Biquad filter;
    long rain_control_frames;
    long rain_until;
    double rain_target;
    double rain_env;
    double rain_smooth;
    double ocean_phase;
    double ocean_step;
    long wind_control_frames;
    long wind_until;
    double wind_center_phase;
    double wind_gain_phase;
    double wind_center_step;
    double wind_gain_step;
    double fan_hum_phase;
    double fan_hum_step;
} VoiceState;

typedef struct {
    PyObject_HEAD
    long sample_rate;
    long ramp_frames;
    double gain_current[VOICE_COUNT];
    double gain_target[VOICE_COUNT];
    double gain_step[VOICE_COUNT];
    long gain_remaining[VOICE_COUNT];
    double master_current;
    double master_target;
    double master_step;
    long master_remaining;
    VoiceState voices[VOICE_COUNT];
} NativeMixer;

static PyObject *g_urandom = NULL;

static inline double clamp1(double value) {
    if (value > 1.0) {
        return 1.0;
    }
    if (value < -1.0) {
        return -1.0;
    }
    return value;
}

static int ensure_urandom(void) {
    if (g_urandom != NULL) {
        return 0;
    }
    PyObject *os_module = PyImport_ImportModule("os");
    if (os_module == NULL) {
        return -1;
    }
    g_urandom = PyObject_GetAttrString(os_module, "urandom");
    Py_DECREF(os_module);
    return g_urandom == NULL ? -1 : 0;
}

static int fill_uniform(double *dst, Py_ssize_t count) {
    if (count <= 0) {
        return 0;
    }
    if (ensure_urandom() < 0) {
        return -1;
    }
    PyObject *arg = PyLong_FromSsize_t(count * 2);
    if (arg == NULL) {
        return -1;
    }
    PyObject *raw = PyObject_CallFunctionObjArgs(g_urandom, arg, NULL);
    Py_DECREF(arg);
    if (raw == NULL) {
        return -1;
    }
    if (!PyBytes_Check(raw) || PyBytes_GET_SIZE(raw) != count * 2) {
        Py_DECREF(raw);
        PyErr_SetString(PyExc_RuntimeError, "os.urandom returned unexpected bytes");
        return -1;
    }
    const unsigned char *bytes = (const unsigned char *)PyBytes_AS_STRING(raw);
    for (Py_ssize_t i = 0; i < count; i++) {
        unsigned int value =
            (unsigned int)bytes[2 * i] | ((unsigned int)bytes[2 * i + 1] << 8);
        dst[i] = (double)value / 32767.5 - 1.0;
    }
    Py_DECREF(raw);
    return 0;
}

static void set_low_pass(Coeffs *c, long sample_rate, double cutoff, double q) {
    double omega = TWO_PI * cutoff / (double)sample_rate;
    double cosine = cos(omega);
    double alpha = sin(omega) / (2.0 * q);
    double a0 = 1.0 + alpha;
    c->b0 = (1.0 - cosine) / (2.0 * a0);
    c->b1 = (1.0 - cosine) / a0;
    c->b2 = (1.0 - cosine) / (2.0 * a0);
    c->a1 = -2.0 * cosine / a0;
    c->a2 = (1.0 - alpha) / a0;
}

static void set_band_pass(Coeffs *c, long sample_rate, double cutoff, double q) {
    double omega = TWO_PI * cutoff / (double)sample_rate;
    double cosine = cos(omega);
    double alpha = sin(omega) / (2.0 * q);
    double a0 = 1.0 + alpha;
    c->b0 = alpha / a0;
    c->b1 = 0.0;
    c->b2 = -alpha / a0;
    c->a1 = -2.0 * cosine / a0;
    c->a2 = (1.0 - alpha) / a0;
}

static void set_high_shelf(Coeffs *c, long sample_rate, double cutoff,
                           double gain_db, double slope) {
    double omega = TWO_PI * cutoff / (double)sample_rate;
    double cosine = cos(omega);
    double sine = sin(omega);
    double amplitude = pow(10.0, gain_db / 40.0);
    double alpha = sine / 2.0 *
                   sqrt((amplitude + 1.0 / amplitude) * (1.0 / slope - 1.0) + 2.0);
    double two_sqrt_a_alpha = 2.0 * sqrt(amplitude) * alpha;
    double a0 = (amplitude + 1.0) - (amplitude - 1.0) * cosine +
                two_sqrt_a_alpha;
    c->b0 = amplitude *
            ((amplitude + 1.0) + (amplitude - 1.0) * cosine +
             two_sqrt_a_alpha) /
            a0;
    c->b1 = -2.0 * amplitude *
            ((amplitude - 1.0) + (amplitude + 1.0) * cosine) / a0;
    c->b2 = amplitude *
            ((amplitude + 1.0) + (amplitude - 1.0) * cosine -
             two_sqrt_a_alpha) /
            a0;
    c->a1 = 2.0 * ((amplitude - 1.0) - (amplitude + 1.0) * cosine) / a0;
    c->a2 = ((amplitude + 1.0) - (amplitude - 1.0) * cosine -
             two_sqrt_a_alpha) /
            a0;
}

static inline double biquad_process(Biquad *filter, double x) {
    double y = filter->c.b0 * x + filter->z1;
    filter->z1 = filter->c.b1 * x - filter->c.a1 * y + filter->z2;
    filter->z2 = filter->c.b2 * x - filter->c.a2 * y;
    return y;
}

static long round_frames(double value) {
    return (long)(value + 0.5);
}

static void init_voice(NativeMixer *mixer, int index) {
    VoiceState *voice = &mixer->voices[index];
    memset(voice, 0, sizeof(*voice));
    voice->enabled = 1;
    long sr = mixer->sample_rate;
    if (index == VOICE_PINK) {
        /* state fields already zero */
    } else if (index == VOICE_RAIN) {
        set_high_shelf(&voice->filter.c, sr, 4000.0, 4.0, 1.0);
        voice->rain_control_frames = round_frames(0.35 * (double)sr);
        if (voice->rain_control_frames < 1) {
            voice->rain_control_frames = 1;
        }
        voice->rain_until = 0;
        voice->rain_target = 1.0;
        voice->rain_env = 1.0;
        voice->rain_smooth = 1.0 - exp(-1.0 / (0.5 * (double)sr));
    } else if (index == VOICE_OCEAN) {
        set_low_pass(&voice->filter.c, sr, 500.0, 0.7071067811865476);
        voice->ocean_phase = 0.0;
        voice->ocean_step = 1.0 / (9.5 * (double)sr);
    } else if (index == VOICE_WIND) {
        voice->wind_control_frames = round_frames(0.004 * (double)sr);
        if (voice->wind_control_frames < 1) {
            voice->wind_control_frames = 1;
        }
        set_band_pass(&voice->filter.c, sr, 180.0, 3.2);
        voice->wind_until = 0;
        voice->wind_center_step = 1.0 / (14.0 * (double)sr);
        voice->wind_gain_step = 1.0 / (8.5 * (double)sr);
    } else if (index == VOICE_FAN) {
        set_low_pass(&voice->filter.c, sr, 230.0, 0.7071067811865476);
        voice->fan_hum_phase = 0.0;
        voice->fan_hum_step = TWO_PI * 60.0 / (double)sr;
    }
}

static inline double next_gain(NativeMixer *mixer, int index) {
    if (mixer->gain_remaining[index] > 0) {
        double current =
            mixer->gain_current[index] + mixer->gain_step[index];
        long remaining = mixer->gain_remaining[index] - 1;
        if (remaining == 0) {
            mixer->gain_current[index] = mixer->gain_target[index];
        } else {
            mixer->gain_current[index] = current;
        }
        mixer->gain_remaining[index] = remaining;
    }
    return mixer->gain_current[index];
}

static inline void accumulate(double *mixed, double *sum_gain,
                              Py_ssize_t frame, double gain, double sample) {
    sum_gain[frame] += gain;
    if (gain != 0.0) {
        mixed[frame] += gain * sample;
    }
}

static int render_white(NativeMixer *mixer, VoiceState *voice,
                        Py_ssize_t frames, double *rnd1, double *rnd2,
                        double *mixed, double *sum_gain) {
    (void)voice;
    (void)rnd2;
    if (fill_uniform(rnd1, frames) < 0) {
        return -1;
    }
    for (Py_ssize_t i = 0; i < frames; i++) {
        double gain = next_gain(mixer, VOICE_WHITE);
        accumulate(mixed, sum_gain, i, gain, clamp1(rnd1[i]));
    }
    return 0;
}

static int render_pink(NativeMixer *mixer, VoiceState *voice,
                       Py_ssize_t frames, double *rnd1, double *rnd2,
                       double *mixed, double *sum_gain) {
    (void)rnd2;
    if (fill_uniform(rnd1, frames) < 0) {
        return -1;
    }
    double b0 = voice->b0;
    double b1 = voice->b1;
    double b2 = voice->b2;
    double b3 = voice->b3;
    double b4 = voice->b4;
    double b5 = voice->b5;
    double b6 = voice->b6;
    for (Py_ssize_t i = 0; i < frames; i++) {
        double white = rnd1[i];
        b0 = 0.99886 * b0 + white * 0.0555179;
        b1 = 0.99332 * b1 + white * 0.0750759;
        b2 = 0.96900 * b2 + white * 0.1538520;
        b3 = 0.86650 * b3 + white * 0.3104856;
        b4 = 0.55000 * b4 + white * 0.5329522;
        b5 = -0.7616 * b5 - white * 0.0168980;
        double pink = b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362;
        b6 = white * 0.115926;
        double sample = clamp1(pink * 0.15);
        double gain = next_gain(mixer, VOICE_PINK);
        accumulate(mixed, sum_gain, i, gain, sample);
    }
    voice->b0 = b0;
    voice->b1 = b1;
    voice->b2 = b2;
    voice->b3 = b3;
    voice->b4 = b4;
    voice->b5 = b5;
    voice->b6 = b6;
    return 0;
}

static int render_brown(NativeMixer *mixer, VoiceState *voice,
                        Py_ssize_t frames, double *rnd1, double *rnd2,
                        double *mixed, double *sum_gain) {
    (void)rnd2;
    if (fill_uniform(rnd1, frames) < 0) {
        return -1;
    }
    double state = voice->brown_state;
    for (Py_ssize_t i = 0; i < frames; i++) {
        state = (state + 0.01 * rnd1[i]) / 1.01;
        double sample = clamp1(state * 4.95);
        double gain = next_gain(mixer, VOICE_BROWN);
        accumulate(mixed, sum_gain, i, gain, sample);
    }
    voice->brown_state = state;
    return 0;
}

static int render_rain(NativeMixer *mixer, VoiceState *voice,
                       Py_ssize_t frames, double *rnd1, double *rnd2,
                       double *mixed, double *sum_gain) {
    double b0 = voice->b0;
    double b1 = voice->b1;
    double b2 = voice->b2;
    double b3 = voice->b3;
    double b4 = voice->b4;
    double b5 = voice->b5;
    double b6 = voice->b6;
    double envelope = voice->rain_env;
    double target = voice->rain_target;
    double smooth = voice->rain_smooth;
    long until = voice->rain_until;
    long control = voice->rain_control_frames;
    Py_ssize_t position = 0;
    while (position < frames) {
        if (until <= 0) {
            if (fill_uniform(rnd2, 1) < 0) {
                voice->b0 = b0;
                voice->b1 = b1;
                voice->b2 = b2;
                voice->b3 = b3;
                voice->b4 = b4;
                voice->b5 = b5;
                voice->b6 = b6;
                voice->rain_env = envelope;
                voice->rain_target = target;
                voice->rain_until = until;
                return -1;
            }
            target = 0.86 + 0.14 * rnd2[0];
            until = control;
        }
        Py_ssize_t remaining = frames - position;
        Py_ssize_t take = remaining < until ? remaining : (Py_ssize_t)until;
        if (fill_uniform(rnd1, take) < 0) {
            voice->b0 = b0;
            voice->b1 = b1;
            voice->b2 = b2;
            voice->b3 = b3;
            voice->b4 = b4;
            voice->b5 = b5;
            voice->b6 = b6;
            voice->rain_env = envelope;
            voice->rain_target = target;
            voice->rain_until = until;
            return -1;
        }
        for (Py_ssize_t i = 0; i < take; i++) {
            double white = rnd1[i];
            b0 = 0.99886 * b0 + white * 0.0555179;
            b1 = 0.99332 * b1 + white * 0.0750759;
            b2 = 0.96900 * b2 + white * 0.1538520;
            b3 = 0.86650 * b3 + white * 0.3104856;
            b4 = 0.55000 * b4 + white * 0.5329522;
            b5 = -0.7616 * b5 - white * 0.0168980;
            double pink = b0 + b1 + b2 + b3 + b4 + b5 + b6 +
                          white * 0.5362;
            b6 = white * 0.115926;
            double shaped = biquad_process(&voice->filter,
                                           clamp1(pink * 0.15));
            envelope += (target - envelope) * smooth;
            double sample = clamp1(shaped * envelope);
            double gain = next_gain(mixer, VOICE_RAIN);
            accumulate(mixed, sum_gain, position + i, gain, sample);
        }
        position += take;
        until -= (long)take;
    }
    voice->b0 = b0;
    voice->b1 = b1;
    voice->b2 = b2;
    voice->b3 = b3;
    voice->b4 = b4;
    voice->b5 = b5;
    voice->b6 = b6;
    voice->rain_env = envelope;
    voice->rain_target = target;
    voice->rain_until = until;
    return 0;
}

static int render_ocean(NativeMixer *mixer, VoiceState *voice,
                        Py_ssize_t frames, double *rnd1, double *rnd2,
                        double *mixed, double *sum_gain) {
    (void)rnd2;
    if (fill_uniform(rnd1, frames) < 0) {
        return -1;
    }
    double brown_state = voice->brown_state;
    double phase = voice->ocean_phase;
    double step = voice->ocean_step;
    const double rise = 0.38;
    for (Py_ssize_t i = 0; i < frames; i++) {
        brown_state = (brown_state + 0.01 * rnd1[i]) / 1.01;
        double brown = clamp1(brown_state * 4.95);
        double filtered = biquad_process(&voice->filter, brown);
        double swell;
        if (phase < rise) {
            swell = 0.5 - 0.5 * cos(3.14159265358979323846 * phase / rise);
        } else {
            swell = 0.5 + 0.5 * cos(3.14159265358979323846 *
                                   (phase - rise) / (1.0 - rise));
        }
        double envelope = 0.25 + (1.0 - 0.25) * swell;
        double sample = clamp1(filtered * envelope);
        double gain = next_gain(mixer, VOICE_OCEAN);
        accumulate(mixed, sum_gain, i, gain, sample);
        phase += step;
        if (phase >= 1.0) {
            phase -= 1.0;
        }
    }
    voice->brown_state = brown_state;
    voice->ocean_phase = phase;
    return 0;
}

static int render_wind(NativeMixer *mixer, VoiceState *voice,
                       Py_ssize_t frames, double *rnd1, double *rnd2,
                       double *mixed, double *sum_gain) {
    double b0 = voice->b0;
    double b1 = voice->b1;
    double b2 = voice->b2;
    double b3 = voice->b3;
    double b4 = voice->b4;
    double b5 = voice->b5;
    double b6 = voice->b6;
    double center_phase = voice->wind_center_phase;
    double gain_phase = voice->wind_gain_phase;
    double center_step = voice->wind_center_step;
    double gain_step = voice->wind_gain_step;
    double center_low = 180.0;
    double center_high = 900.0;
    double center_ratio = center_high / center_low;
    long until = voice->wind_until;
    long control = voice->wind_control_frames;
    Py_ssize_t position = 0;
    while (position < frames) {
        if (until <= 0) {
            double lfo = 0.5 - 0.5 * cos(TWO_PI * center_phase);
            double center = center_low * pow(center_ratio, lfo);
            set_band_pass(&voice->filter.c, mixer->sample_rate, center,
                          3.2);
            until = control;
        }
        Py_ssize_t remaining = frames - position;
        Py_ssize_t take = remaining < until ? remaining : (Py_ssize_t)until;
        if (fill_uniform(rnd1, take) < 0 ||
            fill_uniform(rnd2, take) < 0) {
            goto wind_error;
        }
        for (Py_ssize_t i = 0; i < take; i++) {
            double white = clamp1(rnd1[i]);
            double pink_white = rnd2[i];
            b0 = 0.99886 * b0 + pink_white * 0.0555179;
            b1 = 0.99332 * b1 + pink_white * 0.0750759;
            b2 = 0.96900 * b2 + pink_white * 0.1538520;
            b3 = 0.86650 * b3 + pink_white * 0.3104856;
            b4 = 0.55000 * b4 + pink_white * 0.5329522;
            b5 = -0.7616 * b5 - pink_white * 0.0168980;
            double pink = b0 + b1 + b2 + b3 + b4 + b5 + b6 +
                          pink_white * 0.5362;
            b6 = pink_white * 0.115926;
            double pink_sample = clamp1(pink * 0.15);
            double mixed_input = 0.5 * (white + pink_sample);
            double filtered = biquad_process(&voice->filter, mixed_input);
            double gain = 0.55 + 0.45 *
                              (0.5 - 0.5 * cos(TWO_PI * gain_phase));
            double sample = clamp1(filtered * gain * 4.0);
            double voice_gain = next_gain(mixer, VOICE_WIND);
            accumulate(mixed, sum_gain, position + i, voice_gain, sample);
            center_phase += center_step;
            if (center_phase >= 1.0) {
                center_phase -= 1.0;
            }
            gain_phase += gain_step;
            if (gain_phase >= 1.0) {
                gain_phase -= 1.0;
            }
        }
        position += take;
        until -= (long)take;
    }
    voice->b0 = b0;
    voice->b1 = b1;
    voice->b2 = b2;
    voice->b3 = b3;
    voice->b4 = b4;
    voice->b5 = b5;
    voice->b6 = b6;
    voice->wind_center_phase = center_phase;
    voice->wind_gain_phase = gain_phase;
    voice->wind_until = until;
    return 0;

wind_error:
    voice->b0 = b0;
    voice->b1 = b1;
    voice->b2 = b2;
    voice->b3 = b3;
    voice->b4 = b4;
    voice->b5 = b5;
    voice->b6 = b6;
    voice->wind_center_phase = center_phase;
    voice->wind_gain_phase = gain_phase;
    voice->wind_until = until;
    return -1;
}

static int render_fan(NativeMixer *mixer, VoiceState *voice,
                      Py_ssize_t frames, double *rnd1, double *rnd2,
                      double *mixed, double *sum_gain) {
    if (fill_uniform(rnd1, frames) < 0 ||
        fill_uniform(rnd2, frames) < 0) {
        return -1;
    }
    double brown_state = voice->brown_state;
    double b0 = voice->b0;
    double b1 = voice->b1;
    double b2 = voice->b2;
    double b3 = voice->b3;
    double b4 = voice->b4;
    double b5 = voice->b5;
    double b6 = voice->b6;
    double hum_phase = voice->fan_hum_phase;
    double hum_step = voice->fan_hum_step;
    for (Py_ssize_t i = 0; i < frames; i++) {
        brown_state = (brown_state + 0.01 * rnd1[i]) / 1.01;
        double brown = clamp1(brown_state * 4.95);
        double pink_white = rnd2[i];
        b0 = 0.99886 * b0 + pink_white * 0.0555179;
        b1 = 0.99332 * b1 + pink_white * 0.0750759;
        b2 = 0.96900 * b2 + pink_white * 0.1538520;
        b3 = 0.86650 * b3 + pink_white * 0.3104856;
        b4 = 0.55000 * b4 + pink_white * 0.5329522;
        b5 = -0.7616 * b5 - pink_white * 0.0168980;
        double pink = b0 + b1 + b2 + b3 + b4 + b5 + b6 +
                      pink_white * 0.5362;
        b6 = pink_white * 0.115926;
        double pink_sample = clamp1(pink * 0.15);
        double blend = 0.6 * brown + 0.4 * pink_sample;
        double filtered = biquad_process(&voice->filter, blend);
        double hum = 0.05 * sin(hum_phase);
        double sample = clamp1(filtered + hum);
        double gain = next_gain(mixer, VOICE_FAN);
        accumulate(mixed, sum_gain, i, gain, sample);
        hum_phase += hum_step;
        if (hum_phase >= TWO_PI) {
            hum_phase -= TWO_PI;
        }
    }
    voice->brown_state = brown_state;
    voice->b0 = b0;
    voice->b1 = b1;
    voice->b2 = b2;
    voice->b3 = b3;
    voice->b4 = b4;
    voice->b5 = b5;
    voice->b6 = b6;
    voice->fan_hum_phase = hum_phase;
    return 0;
}

static PyObject *native_mixer_new(PyTypeObject *type, PyObject *args,
                                  PyObject *kwargs) {
    (void)kwargs;
    long sample_rate;
    double master;
    PyObject *gains_obj;
    if (!PyArg_ParseTuple(args, "lOd", &sample_rate, &gains_obj, &master)) {
        return NULL;
    }
    if (sample_rate < 16000 || sample_rate > 96000) {
        PyErr_SetString(PyExc_ValueError,
                        "sample_rate must be an integer in [16000, 96000]");
        return NULL;
    }
    PyObject *seq = PySequence_Fast(gains_obj, "gains must be a sequence");
    if (seq == NULL) {
        return NULL;
    }
    if (PySequence_Fast_GET_SIZE(seq) != VOICE_COUNT) {
        Py_DECREF(seq);
        PyErr_SetString(PyExc_ValueError, "gains must have 7 values");
        return NULL;
    }
    double gains[VOICE_COUNT];
    for (int i = 0; i < VOICE_COUNT; i++) {
        gains[i] = PyFloat_AsDouble(PySequence_Fast_GET_ITEM(seq, i));
        if (PyErr_Occurred()) {
            Py_DECREF(seq);
            return NULL;
        }
    }
    Py_DECREF(seq);
    NativeMixer *self = (NativeMixer *)type->tp_alloc(type, 0);
    if (self == NULL) {
        return NULL;
    }
    self->sample_rate = sample_rate;
    self->ramp_frames = round_frames(0.020 * (double)sample_rate);
    if (self->ramp_frames < 1) {
        self->ramp_frames = 1;
    }
    self->master_current = master;
    self->master_target = master;
    self->master_step = 0.0;
    self->master_remaining = 0;
    for (int i = 0; i < VOICE_COUNT; i++) {
        self->gain_current[i] = gains[i];
        self->gain_target[i] = gains[i];
        self->gain_step[i] = 0.0;
        self->gain_remaining[i] = 0;
        self->voices[i].enabled = 0;
        if (gains[i] != 0.0) {
            init_voice(self, i);
        }
    }
    return (PyObject *)self;
}

static void native_mixer_dealloc(NativeMixer *self) {
    Py_TYPE(self)->tp_free((PyObject *)self);
}

static PyObject *native_mixer_set_voice(NativeMixer *self, PyObject *args) {
    int index;
    double gain;
    if (!PyArg_ParseTuple(args, "id", &index, &gain)) {
        return NULL;
    }
    if (index < 0 || index >= VOICE_COUNT) {
        PyErr_SetString(PyExc_ValueError, "voice index out of range");
        return NULL;
    }
    if (gain > 0.0 && !self->voices[index].enabled) {
        init_voice(self, index);
    }
    double current = self->gain_current[index];
    self->gain_target[index] = gain;
    self->gain_step[index] = (gain - current) / (double)self->ramp_frames;
    self->gain_remaining[index] = self->ramp_frames;
    Py_RETURN_NONE;
}

static PyObject *native_mixer_set_master(NativeMixer *self, PyObject *args) {
    double gain;
    if (!PyArg_ParseTuple(args, "d", &gain)) {
        return NULL;
    }
    self->master_target = gain;
    self->master_step =
        (gain - self->master_current) / (double)self->ramp_frames;
    self->master_remaining = self->ramp_frames;
    Py_RETURN_NONE;
}

static PyObject *native_mixer_render(NativeMixer *self, PyObject *arg) {
    Py_ssize_t frames = PyLong_AsSsize_t(arg);
    if (frames == -1 && PyErr_Occurred()) {
        return NULL;
    }
    if (frames <= 0) {
        PyErr_SetString(PyExc_ValueError, "frames must be a positive integer");
        return NULL;
    }
    double *rnd1 = NULL;
    double *rnd2 = NULL;
    double *mixed = NULL;
    double *sum_gain = NULL;
    PyObject *output = NULL;
    rnd1 = (double *)PyMem_Malloc((size_t)frames * sizeof(double));
    rnd2 = (double *)PyMem_Malloc((size_t)frames * sizeof(double));
    mixed = (double *)PyMem_Calloc((size_t)frames, sizeof(double));
    sum_gain = (double *)PyMem_Calloc((size_t)frames, sizeof(double));
    if (rnd1 == NULL || rnd2 == NULL || mixed == NULL ||
        sum_gain == NULL) {
        PyErr_NoMemory();
        goto cleanup;
    }
    for (int i = 0; i < VOICE_COUNT; i++) {
        VoiceState *voice = &self->voices[i];
        if (!voice->enabled) {
            continue;
        }
        int result = 0;
        switch (i) {
            case VOICE_WHITE:
                result = render_white(self, voice, frames, rnd1, rnd2,
                                      mixed, sum_gain);
                break;
            case VOICE_PINK:
                result = render_pink(self, voice, frames, rnd1, rnd2,
                                     mixed, sum_gain);
                break;
            case VOICE_BROWN:
                result = render_brown(self, voice, frames, rnd1, rnd2,
                                      mixed, sum_gain);
                break;
            case VOICE_RAIN:
                result = render_rain(self, voice, frames, rnd1, rnd2,
                                     mixed, sum_gain);
                break;
            case VOICE_OCEAN:
                result = render_ocean(self, voice, frames, rnd1, rnd2,
                                      mixed, sum_gain);
                break;
            case VOICE_WIND:
                result = render_wind(self, voice, frames, rnd1, rnd2,
                                     mixed, sum_gain);
                break;
            case VOICE_FAN:
                result = render_fan(self, voice, frames, rnd1, rnd2,
                                    mixed, sum_gain);
                break;
        }
        if (result < 0) {
            goto cleanup;
        }
    }
    output = PyList_New(frames);
    if (output == NULL) {
        goto cleanup;
    }
    const double max_limited = nextafter(1.0, 0.0);
    for (Py_ssize_t i = 0; i < frames; i++) {
        if (self->master_remaining > 0) {
            double current = self->master_current + self->master_step;
            long remaining = self->master_remaining - 1;
            if (remaining == 0) {
                self->master_current = self->master_target;
            } else {
                self->master_current = current;
            }
            self->master_remaining = remaining;
        }
        double value = mixed[i];
        if (sum_gain[i] > 1.0) {
            double magnitude = fabs(value);
            if (magnitude > 0.8) {
                magnitude = 0.8 + 0.2 * tanh((magnitude - 0.8) / 0.2);
                if (magnitude >= 1.0) {
                    magnitude = max_limited;
                }
            }
            value = copysign(magnitude, value);
        }
        value *= self->master_current;
        if (value > 1.0) {
            value = 1.0;
        } else if (value < -1.0) {
            value = -1.0;
        }
        PyObject *item = PyFloat_FromDouble(value);
        if (item == NULL) {
            Py_CLEAR(output);
            goto cleanup;
        }
        PyList_SET_ITEM(output, i, item);
    }

cleanup:
    PyMem_Free(rnd1);
    PyMem_Free(rnd2);
    PyMem_Free(mixed);
    PyMem_Free(sum_gain);
    return output;
}

static PyObject *native_mixer_voice_current(NativeMixer *self,
                                            PyObject *arg) {
    long index = PyLong_AsLong(arg);
    if (index == -1 && PyErr_Occurred()) {
        return NULL;
    }
    if (index < 0 || index >= VOICE_COUNT) {
        PyErr_SetString(PyExc_ValueError, "voice index out of range");
        return NULL;
    }
    return PyFloat_FromDouble(self->gain_current[index]);
}

static PyObject *native_mixer_master_current(NativeMixer *self,
                                             PyObject *Py_UNUSED(ignored)) {
    return PyFloat_FromDouble(self->master_current);
}

static PyMethodDef native_mixer_methods[] = {
    {"set_voice", (PyCFunction)native_mixer_set_voice, METH_VARARGS,
     "Set a voice target gain."},
    {"set_master", (PyCFunction)native_mixer_set_master, METH_VARARGS,
     "Set the master target volume."},
    {"render", (PyCFunction)native_mixer_render, METH_O,
     "Render a block and return a list of floats."},
    {"voice_current", (PyCFunction)native_mixer_voice_current, METH_O,
     "Return the current voice gain."},
    {"master_current", (PyCFunction)native_mixer_master_current,
     METH_NOARGS, "Return the current master volume."},
    {NULL, NULL, 0, NULL}
};

static PyTypeObject NativeMixerType = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "focusnoise._native.NativeMixer",
    .tp_basicsize = sizeof(NativeMixer),
    .tp_flags = Py_TPFLAGS_DEFAULT,
    .tp_new = native_mixer_new,
    .tp_dealloc = (destructor)native_mixer_dealloc,
    .tp_methods = native_mixer_methods,
    .tp_doc = "Compiled crypto-mode mixer renderer.",
};

static struct PyModuleDef native_module = {
    PyModuleDef_HEAD_INIT,
    "_native",
    "Compiled mixer helper for the NumPy backend.",
    -1,
    NULL,
};

PyMODINIT_FUNC PyInit__native(void) {
    if (PyType_Ready(&NativeMixerType) < 0) {
        return NULL;
    }
    PyObject *module = PyModule_Create(&native_module);
    if (module == NULL) {
        return NULL;
    }
    Py_INCREF(&NativeMixerType);
    if (PyModule_AddObject(module, "NativeMixer",
                           (PyObject *)&NativeMixerType) < 0) {
        Py_DECREF(&NativeMixerType);
        Py_DECREF(module);
        return NULL;
    }
    return module;
}
