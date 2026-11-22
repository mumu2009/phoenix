/* asr_words_spans.hpp - phoenix.asr.v1 word spans (the ASR -> env-gate seam).

   DEFECT THIS FIXES (doc/v10.1/audio_env_decomp_wiring.md §3.4 / limitation 6):
   SpeakIO::recognizeSpeech() parsed the Vosk final result but kept only the
   plain text, so the per-word start/end timings were thrown away.  The env
   decomposer's word gate (audio_env_unit_wiring.hpp) therefore never saw a
   word span and always degraded to the utterance-level test.  This header is
   the ONE place that turns an ASR engine result into the `phoenix.asr.v1`
   object the gate parses (audio_env_decomposer.cpp::parseAsrWordsJson).

   Contract (doc/v10.1/audio_signal_matrix.md §A.2, exact):
     {"schema":"phoenix.asr.v1","model":"vosk","role":"external black box",
      "timestampMethod":"...","spanUnits":"ms",
      "words":[{"text":"TURN","start_ms":120,"end_ms":340,"conf":0.97}]}

   `text` / `start_ms` / `end_ms` / `conf` are the CONTRACT key names and the
   gate's primary keys.  Every timed word also carries the shorthand aliases
   `word` / `startMs` / `endMs` (same values, same unit) so callers written
   against `{word, startMs, endMs, conf}` keep working.  The gate selects the
   unit by KEY NAME (`*_ms` / `*Ms` = milliseconds, bare `start`/`end` = Vosk's
   native seconds), never by the presence of a `word` key - that heuristic is
   what made a v1 object with aliases unsafe.

   HONESTY RULES (no fabricated spans, fail-open):
     * a word whose timing is missing/invalid is emitted WITHOUT start/end keys
       and flagged `"timed": false`; it is never given a guessed span;
     * `spansPresent` / `spansCoverage` count only words that carry a usable
       span (end > start >= 0), so the caller can state the real coverage;
     * a malformed/unavailable ASR result yields `ok:false` + an empty word
       list; it does not invent text or timings.

   Used by: speak_io.cpp (producer) and tools/asr_words_spans_test.cpp (the
   isolated contract test).  Header-only + jsoncpp, no Vosk/Eigen dependency, so
   the contract can be tested without a Vosk install.
*/
#ifndef PHOENIX_ASR_WORDS_SPANS_HPP
#define PHOENIX_ASR_WORDS_SPANS_HPP

#include <json/json.h>

#include <cmath>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <string>
#include <vector>

namespace phoenix
{
namespace speech
{

inline constexpr const char *kAsrWordsSchema = "phoenix.asr.v1";

/* One recognised word.  startMs/endMs are -1 when the engine gave no timing;
   hasTiming() is the ONLY definition of "this word carries a span". */
struct AsrWordSpan
{
    std::string word;
    std::int64_t startMs{-1};
    std::int64_t endMs{-1};
    double conf{0.0};

    bool hasTiming() const { return startMs >= 0 && endMs > startMs; }
};

/* Result of parsing one engine payload.  ok == false means the payload could
   not be understood (fail-open: no words, no spans, caller keeps the text it
   already had if any). */
struct AsrWordsParseResult
{
    bool ok{false};
    std::string error;
    std::string text;
    std::vector<AsrWordSpan> words;
    std::size_t timedWords{0};

    double spansCoverage() const
    {
        return words.empty() ? 0.0
                             : static_cast<double>(timedWords) /
                                   static_cast<double>(words.size());
    }
};

namespace detail
{

inline std::string trimAsciiSpaces(const std::string &s)
{
    std::size_t b = 0, e = s.size();
    auto sp = [](char c) { return c == ' ' || c == '\t' || c == '\r' || c == '\n'; };
    while (b < e && sp(s[b])) ++b;
    while (e > b && sp(s[e - 1])) --e;
    return s.substr(b, e - b);
}

/* Numeric member lookup; rejects bools (jsoncpp reports them as numeric-ish
   in some conversions) and non-finite values so nothing is fabricated. */
inline bool numericMember(const Json::Value &obj, const char *key, double *out)
{
    if (!obj.isObject() || !obj.isMember(key)) return false;
    const Json::Value &v = obj[key];
    if (!v.isNumeric()) return false;
    const double d = v.asDouble();
    if (!std::isfinite(d)) return false;
    *out = d;
    return true;
}

}  // namespace detail

/* Parse a Vosk final result (`{"text":..,"result":[{"word","start","end","conf"}]}`,
   start/end in SECONDS) - or an already-built phoenix.asr.v1 object
   (`words[]`, milliseconds) - or a bare array of either shape.  Never throws.
   A `result: []` (silence) is a valid empty parse: ok == true, zero words. */
inline AsrWordsParseResult parseVoskResultWords(const std::string &voskResultJson)
{
    AsrWordsParseResult r;
    if (voskResultJson.empty())
    {
        r.ok = true; /* nothing to parse: an empty ASR result is honest */
        return r;
    }
    Json::Value root;
    try
    {
        Json::CharReaderBuilder builder;
        std::unique_ptr<Json::CharReader> reader(builder.newCharReader());
        std::string errs;
        if (!reader->parse(voskResultJson.data(),
                           voskResultJson.data() + voskResultJson.size(), &root,
                           &errs))
        {
            r.error = "ASR result is not JSON: " + errs;
            return r; /* fail-open: no words, no spans */
        }
    }
    catch (const std::exception &e)
    {
        r.error = std::string("ASR result parse threw: ") + e.what();
        return r;
    }
    catch (...)
    {
        r.error = "ASR result parse threw";
        return r;
    }

    const Json::Value *arr = nullptr;
    if (root.isArray())
    {
        arr = &root;
    }
    else if (root.isObject())
    {
        if (root.isMember("result") && root["result"].isArray())
            arr = &root["result"];
        else if (root.isMember("words") && root["words"].isArray())
            arr = &root["words"];
    }

    if (root.isObject() && root.isMember("text") && root["text"].isString())
        r.text = root["text"].asString();

    r.ok = true;
    if (!arr) return r;

    r.words.reserve(arr->size());
    for (const auto &item : *arr)
    {
        if (!item.isObject()) continue;
        AsrWordSpan s;
        if (item.isMember("word") && item["word"].isString())
            s.word = detail::trimAsciiSpaces(item["word"].asString());
        else if (item.isMember("text") && item["text"].isString())
            s.word = detail::trimAsciiSpaces(item["text"].asString());
        if (s.word.empty()) continue;

        double start = 0.0, end = 0.0, conf = 0.0;
        bool haveStart = false, haveEnd = false;
        bool startIsMs = false, endIsMs = false;
        /* unit is decided by the KEY, not by any other field */
        if (detail::numericMember(item, "start_ms", &start))
        {
            haveStart = true;
            startIsMs = true;
        }
        else if (detail::numericMember(item, "startMs", &start))
        {
            haveStart = true;
            startIsMs = true;
        }
        else if (detail::numericMember(item, "start", &start))
        {
            haveStart = true;
            startIsMs = false; /* Vosk native: seconds */
        }
        if (detail::numericMember(item, "end_ms", &end))
        {
            haveEnd = true;
            endIsMs = true;
        }
        else if (detail::numericMember(item, "endMs", &end))
        {
            haveEnd = true;
            endIsMs = true;
        }
        else if (detail::numericMember(item, "end", &end))
        {
            haveEnd = true;
            endIsMs = false;
        }
        if (haveStart && !startIsMs) start *= 1000.0;
        if (haveEnd && !endIsMs) end *= 1000.0;

        if (haveStart && haveEnd && start >= 0.0 && end > start)
        {
            s.startMs = static_cast<std::int64_t>(std::llround(start));
            s.endMs = static_cast<std::int64_t>(std::llround(end));
            ++r.timedWords;
        }
        if (detail::numericMember(item, "conf", &conf)) s.conf = conf;
        r.words.push_back(std::move(s));
    }

    if (r.text.empty())
    {
        /* Vosk always ships text; if only words[] came back, join them so the
           transcript is not silently lost (no timing is invented here). */
        for (const auto &w : r.words)
        {
            if (!r.text.empty()) r.text.push_back(' ');
            r.text += w.word;
        }
    }
    return r;
}

/* Build the phoenix.asr.v1 object (the packet.metadata["asrWords"] payload). */
inline Json::Value asrWordsV1(const std::vector<AsrWordSpan> &words,
                              const std::string &model,
                              const std::string &timestampMethod,
                              const std::string &text)
{
    Json::Value obj(Json::objectValue);
    obj["schema"] = kAsrWordsSchema;
    obj["model"] = model;
    obj["role"] = "external black box";
    obj["ok"] = true;
    obj["available"] = true;
    obj["timestampMethod"] = timestampMethod;
    obj["spanUnits"] = "ms";

    Json::Value arr(Json::arrayValue);
    std::size_t timed = 0;
    for (const auto &w : words)
    {
        Json::Value e(Json::objectValue);
        e["text"] = w.word; /* contract key */
        e["word"] = w.word; /* shorthand alias (task shape) */
        e["conf"] = w.conf;
        if (w.hasTiming())
        {
            e["start_ms"] = Json::Value::Int64(w.startMs);
            e["end_ms"] = Json::Value::Int64(w.endMs);
            e["startMs"] = Json::Value::Int64(w.startMs);
            e["endMs"] = Json::Value::Int64(w.endMs);
            e["timed"] = true;
            ++timed;
        }
        else
        {
            /* NO fabricated span: the keys are absent, not zeroed */
            e["timed"] = false;
        }
        arr.append(e);
    }
    obj["words"] = arr;
    obj["wordCount"] = static_cast<Json::UInt>(words.size());
    obj["spansPresent"] = static_cast<Json::UInt>(timed);
    obj["spansCoverage"] =
        words.empty() ? 0.0
                      : static_cast<double>(timed) / static_cast<double>(words.size());
    obj["spansFabricated"] = false;
    if (!text.empty()) obj["text"] = text;
    return obj;
}

/* The HAVE_VOSK-off / model-unavailable shape: contract versioned, empty word
   list, no text, no spans, and the reason recorded. */
inline Json::Value asrWordsUnavailable(const std::string &reason)
{
    Json::Value obj = asrWordsV1({}, "vosk", "none (vosk unavailable)", std::string());
    obj["ok"] = false;
    obj["available"] = false;
    obj["error"] = reason;
    return obj;
}

/* Compact JSON string, exactly what metadata["asrWords"] stores. */
inline std::string dumpAsrWordsJson(const Json::Value &v1)
{
    Json::StreamWriterBuilder builder;
    builder["indentation"] = "";
    return Json::writeString(builder, v1);
}

}  // namespace speech
}  // namespace phoenix

#endif  // PHOENIX_ASR_WORDS_SPANS_HPP
