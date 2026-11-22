/* vosk_api_stub.h - SYNTAX-CHECK-ONLY stub of <vosk_api.h>.
 *
 * The live host does not ship the Vosk C headers, so the HAVE_VOSK branch of
 * speak_io.cpp cannot be compiled here.  This stub declares exactly the symbols
 * speak_io.cpp uses (the upstream vosk_api.h typedefs are the same shape:
 * opaque VoskModel/VoskRecognizer handles + these eight functions) so the
 * -DHAVE_VOSK code path can be type-checked without the library.
 *
 * It is NOT a Vosk implementation and must never be linked into a product
 * binary.  Sidecar syntax check only:
 *   g++ -std=c++20 -fsyntax-only -DHAVE_VOSK -Ibuild/tmp/audio_env_v2_20261122/stub speak_io.cpp
 */
#ifndef VOSK_API_STUB_H
#define VOSK_API_STUB_H

#ifdef __cplusplus
extern "C" {
#endif

typedef struct VoskModel VoskModel;
typedef struct VoskRecognizer VoskRecognizer;

VoskModel *vosk_model_new(const char *model_path);
void vosk_model_free(VoskModel *model);
VoskRecognizer *vosk_recognizer_new(VoskModel *model, float sample_rate);
void vosk_recognizer_free(VoskRecognizer *recognizer);
int vosk_recognizer_accept_waveform(VoskRecognizer *recognizer, const char *data,
                                    int length);
const char *vosk_recognizer_final_result(VoskRecognizer *recognizer);
void vosk_set_log_level(int log_level);

#ifdef __cplusplus
}
#endif

#endif /* VOSK_API_STUB_H */
