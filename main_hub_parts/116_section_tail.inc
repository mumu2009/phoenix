// Auto-generated from main.cpp
// Segment: section_tail
// Original lines: 14142-21164

#include "mission_attachments.hpp"

  static double tokenOverlapJaccard(const std::vector<std::string> &a,
                                    const std::vector<std::string> &b) {
    if (a.empty() || b.empty())
      return 0.0;
    std::unordered_set<std::string> sa(a.begin(), a.end());
    std::unordered_set<std::string> sb(b.begin(), b.end());
    double inter = 0.0;
    for (auto &t : sa)
      if (sb.count(t))
        inter++;
    double uni = (double)sa.size() + (double)sb.size() - inter;
    return uni <= 0.0 ? 0.0 : (inter / uni);
  }

  GnnHintSummary buildGnnHintSummary(const json &graphResult,
                                     const json &payload,
                                     const ContextHint &hint) {
    GnnHintSummary out;
    auto runtime = activeRuntime();
    if (!runtime)
      return out;

    std::vector<std::pair<std::string, double>> memes;
    if (graphResult.contains("memes") && graphResult["memes"].is_array()) {
      auto mem = graphResult["memes"];
      auto act = graphResult.value("activation", json::array());
      for (size_t i = 0; i < mem.size(); i++) {
        if (!mem[i].is_string())
          continue;
        double score = 0.0;
        if (act.is_array() && i < act.size() && act[i].is_number())
          score = act[i].get<double>();
        memes.push_back({mem[i].get<std::string>(), score});
      }
    }
    std::sort(memes.begin(), memes.end(),
              [](auto &a, auto &b) { return a.second > b.second; });
    if (memes.size() > 8)
      memes.resize(8);

    std::unordered_set<std::string> seen;
    for (auto &m : memes) {
      auto ws = runtime->getMemeWords(m.first);
      for (auto &w : ws) {
        if (w.empty())
          continue;
        for (auto &t : tokenize(w)) {
          if (t.empty())
            continue;
          if (seen.insert(t).second)
            out.keywords.push_back(t);
          if (out.keywords.size() >= 24)
            break;
        }
        if (out.keywords.size() >= 24)
          break;
      }
      if (out.keywords.size() >= 24)
        break;
    }

    std::vector<std::string> hintTokens;
    if (!hint.text.empty()) {
      hintTokens = tokenize(hint.text);
    } else if (payload.contains("tokens") && payload["tokens"].is_array()) {
      for (auto &t : payload["tokens"])
        if (t.is_string())
          hintTokens.push_back(t.get<std::string>());
    } else if (payload.contains("text") && payload["text"].is_string()) {
      hintTokens = tokenize(payload["text"].get<std::string>());
    }
    out.align = tokenOverlapJaccard(out.keywords, hintTokens);

    if (!out.keywords.empty() ||
        (graphResult.contains("gnnTrace") && graphResult["gnnTrace"].is_object())) {
      double w = std::max(0.15, std::min(1.0, 0.2 + 0.8 * out.align));
      std::ostringstream oss;
      oss << "gnn_stage2|align=" << std::fixed << std::setprecision(2)
          << out.align << "|w=" << std::fixed << std::setprecision(2) << w;
      if (graphResult.contains("gnnTrace") && graphResult["gnnTrace"].is_object()) {
        const auto &tr = graphResult["gnnTrace"];
        if (tr.contains("id") && tr["id"].is_string())
          oss << "|id=" << tr["id"].get<std::string>();
        oss << "|src=";
        int srcN = 0;
        if (tr.contains("seeds") && tr["seeds"].is_array()) {
          std::unordered_map<std::string, std::string> fromByMeme;
          for (auto &s : tr["seeds"]) {
            if (!s.is_object() || !s.contains("meme"))
              continue;
            fromByMeme[s.value("meme", "")] = s.value("from", std::string());
          }
          for (auto &m : memes) {
            if (srcN)
              oss << ";";
            oss << m.first << "<-";
            auto it = fromByMeme.find(m.first);
            if (it != fromByMeme.end() && !it->second.empty())
              oss << it->second;
            else
              oss << "via=walk";
            if (++srcN >= 3)
              break;
          }
        }
        if (srcN == 0)
          oss << "none";
      }
      if (!out.keywords.empty()) {
        oss << "|kw:";
        for (size_t i = 0; i < out.keywords.size(); i++) {
          if (i)
            oss << " ";
          oss << out.keywords[i];
        }
      }
      out.annotation = oss.str();
      if (out.annotation.size() > 768)
        out.annotation.resize(768);
    }
    return out;
  }

  ContextHint harmonizeHintWithGnn(const ContextHint &hint,
                                   double align) const {
    ContextHint out = hint;
    if (out.text.empty())
      return out;
    // When align=0 (no GNN alignment info), preserve the original weight
    // to avoid reducing user-provided contextWeight (e.g., 0.95 -> 0.38)
    if (align <= 0.0) {
      return out;
    }
    double gate = std::max(0.2, std::min(1.0, 0.4 + 0.6 * align));
    out.weight = clamp01(out.weight * gate);
    return out;
  }

  ContextHint extractContextHint(const json &payload) const {
    ContextHint hint;
    if (payload.contains("contextHint") && payload["contextHint"].is_string()) {
      hint.text = payload["contextHint"].get<std::string>();
    } else if (payload.contains("context") && payload["context"].is_string()) {
      hint.text = payload["context"].get<std::string>();
    }
    if (payload.contains("contextMode") && payload["contextMode"].is_string()) {
      hint.mode = payload["contextMode"].get<std::string>();
    }
    if (payload.contains("contextWeight") &&
        payload["contextWeight"].is_number()) {
      hint.weight = payload["contextWeight"].get<double>();
    }
    if (!std::isfinite(hint.weight))
      hint.weight = 0.35;
    hint.weight = std::max(0.0, std::min(1.0, hint.weight));
    auto trim = [](std::string &s) {
      auto start = s.find_first_not_of(" \t\r\n");
      if (start == std::string::npos) {
        s.clear();
        return;
      }
      auto end = s.find_last_not_of(" \t\r\n");
      s = s.substr(start, end - start + 1);
    };
    trim(hint.text);
    trim(hint.mode);
    return hint;
  }

  std::string applyContextHintToText(const std::string &text,
                                     const ContextHint &hint) const {
    if (hint.text.empty() || hint.weight <= 0.0)
      return text;
    std::string cleanedHint = hint.text;
    // Strip the trailing user line if it is the current message, so the
    // concatenated text does not duplicate the user input.
    // The hint text ends with a closing ']' after the last user line.
    if (!text.empty()) {
      std::string userLine = "  User: " + text + "\n";
      if (cleanedHint.size() >= userLine.size() + 1 &&
          cleanedHint.back() == ']' &&
          cleanedHint.compare(cleanedHint.size() - userLine.size() - 1,
                              userLine.size(), userLine) == 0) {
        // Remove the user line and keep the closing ']'.
        cleanedHint.erase(cleanedHint.size() - userLine.size() - 1,
                          userLine.size());
      }
    }
    std::ostringstream oss;
    oss << "[Context hint w=" << std::fixed << std::setprecision(2)
        << hint.weight;
    if (!hint.mode.empty())
      oss << " mode=" << hint.mode;
    oss << "]" << cleanedHint;
    if (text.empty())
      return oss.str();
    std::string result;
    if (hint.weight >= 0.5) {
      result = oss.str() + "\n" + text;
    } else {
      result = text + "\n" + oss.str();
    }
    return result;
  }

  std::string applyContextHintToGraph(const std::string &graphContext,
                                      const ContextHint &hint) const {
    if (hint.text.empty() || hint.weight <= 0.0)
      return graphContext;
    std::ostringstream oss;
    oss << "ctx_stage1";
    if (!hint.mode.empty())
      oss << "|" << hint.mode;
    oss << "|w=" << std::fixed << std::setprecision(2) << hint.weight << ":"
        << hint.text;
    if (graphContext.empty())
      return oss.str();
    if (hint.weight >= 0.5) {
      return oss.str() + "\n" + graphContext;
    }
    return graphContext + "\n" + oss.str();
  }

  static std::vector<float> readFloatArray(const json &arr,
                                           size_t maxItems = 8192) {
    std::vector<float> out;
    if (!arr.is_array())
      return out;
    out.reserve(std::min(arr.size(), maxItems));
    for (size_t i = 0; i < arr.size() && out.size() < maxItems; i++) {
      if (arr[i].is_number()) {
        out.push_back(arr[i].get<float>());
      }
    }
    return out;
  }

  static std::vector<std::vector<float>>
  chunkEmbedding(const std::vector<float> &vec, int dim, int maxChunks = 8) {
    std::vector<std::vector<float>> out;
    if (vec.empty() || dim <= 0)
      return out;
    int total = (int)vec.size();
    int chunks = std::min(maxChunks, (total + dim - 1) / dim);
    out.reserve((size_t)chunks);
    for (int c = 0; c < chunks; c++) {
      std::vector<float> v((size_t)dim, 0.0f);
      int start = c * dim;
      int end = std::min(total, start + dim);
      for (int i = start; i < end; i++) {
        v[(size_t)(i - start)] = vec[(size_t)i];
      }
      float norm = 0.0f;
      for (float x : v)
        norm += x * x;
      norm = std::sqrt(std::max(1e-9f, norm));
      for (auto &x : v)
        x /= norm;
      out.push_back(std::move(v));
    }
    return out;
  }

  static std::string buildImageContextFromJson(const json &img) {
    if (!img.is_object())
      return "";
    if (img.contains("graphContext") && img["graphContext"].is_string()) {
      return img["graphContext"].get<std::string>();
    }
    std::ostringstream oss;
    bool has = false;
    if (img.contains("detections") && img["detections"].is_array()) {
      oss << "vision|labels:";
      size_t count = 0;
      for (auto &d : img["detections"]) {
        if (!d.is_object())
          continue;
        std::string label = d.value("label", "");
        double score = d.value("score", 0.0);
        if (label.empty())
          continue;
        if (count++)
          oss << ",";
        oss << label << "(" << std::fixed << std::setprecision(2) << score
            << ")";
        if (count >= 16)
          break;
      }
      has = count > 0;
    }
    if (img.contains("details") && img["details"].is_array()) {
      if (has)
        oss << "|";
      oss << "details:";
      size_t count = 0;
      for (auto &d : img["details"]) {
        if (!d.is_object())
          continue;
        std::string label = d.value("label", "");
        double score = d.value("score", 0.0);
        if (label.empty())
          continue;
        if (count++)
          oss << ",";
        oss << label << "(" << std::fixed << std::setprecision(2) << score
            << ")";
        if (count >= 16)
          break;
      }
      has = has || (count > 0);
    }
    if (!has)
      return "";
    return oss.str();
  }

  static std::string extractImageContext(const json &payload) {
    if (payload.contains("imageContext") &&
        payload["imageContext"].is_string()) {
      return payload["imageContext"].get<std::string>();
    }
    if (payload.contains("image") && payload["image"].is_object()) {
      return buildImageContextFromJson(payload["image"]);
    }
    if (payload.contains("vision") && payload["vision"].is_object()) {
      return buildImageContextFromJson(payload["vision"]);
    }
    if (payload.contains("imageEmbedding") ||
        payload.contains("imageEmbeddings")) {
      return "vision|embedding";
    }
    return "";
  }

  static std::vector<std::vector<float>>
  extractImageEmbeddings(const json &payload, int dim) {
    std::vector<std::vector<float>> out;
    if (payload.contains("imageEmbeddings") &&
        payload["imageEmbeddings"].is_array()) {
      for (auto &e : payload["imageEmbeddings"]) {
        auto vec = readFloatArray(e);
        auto chunks = chunkEmbedding(vec, dim, 1);
        if (!chunks.empty())
          out.push_back(std::move(chunks.front()));
      }
    }
    if (payload.contains("imageEmbedding")) {
      auto vec = readFloatArray(payload["imageEmbedding"]);
      auto chunks = chunkEmbedding(vec, dim, 8);
      out.insert(out.end(), chunks.begin(), chunks.end());
    }
    if (payload.contains("image") && payload["image"].is_object()) {
      auto &img = payload["image"];
      if (img.contains("embeddings") && img["embeddings"].is_array()) {
        for (auto &e : img["embeddings"]) {
          auto vec = readFloatArray(e);
          auto chunks = chunkEmbedding(vec, dim, 1);
          if (!chunks.empty())
            out.push_back(std::move(chunks.front()));
        }
      }
      if (img.contains("embedding")) {
        auto vec = readFloatArray(img["embedding"]);
        auto chunks = chunkEmbedding(vec, dim, 8);
        out.insert(out.end(), chunks.begin(), chunks.end());
      }
    }
    if (payload.contains("vision") && payload["vision"].is_object()) {
      auto &img = payload["vision"];
      if (img.contains("embeddings") && img["embeddings"].is_array()) {
        for (auto &e : img["embeddings"]) {
          auto vec = readFloatArray(e);
          auto chunks = chunkEmbedding(vec, dim, 1);
          if (!chunks.empty())
            out.push_back(std::move(chunks.front()));
        }
      }
      if (img.contains("embedding")) {
        auto vec = readFloatArray(img["embedding"]);
        auto chunks = chunkEmbedding(vec, dim, 8);
        out.insert(out.end(), chunks.begin(), chunks.end());
      }
    }
    return out;
  }

  static void injectImageContext(json &payload,
                                 const std::string &imageContext) {
    if (imageContext.empty())
      return;
    payload["imageContext"] = imageContext;
    if (payload.contains("text") && payload["text"].is_string()) {
      payload["text"] =
          payload["text"].get<std::string>() + "\n" + imageContext;
    } else if (payload.contains("message") && payload["message"].is_string()) {
      payload["message"] =
          payload["message"].get<std::string>() + "\n" + imageContext;
    }
  }

  std::string buildInferenceCacheKey(const std::string &sessionId,
                                     const std::string &text,
                                     const std::string &graphContext,
                                     int maxTokens) const {
    std::ostringstream oss;
    oss << "v3|s=" << sessionId << "|t=" << text << "|g=" << graphContext
        << "|m=" << maxTokens;
    return sha1Hex(oss.str());
  }

  std::vector<std::vector<float>>
  buildGraphEmbeddings(const json &graphResult, int dim, int rounds = 1) {
    auto runtime = activeRuntime();
    if (!runtime)
      return {};
    std::vector<std::string> ids;
    if (graphResult.contains("memes") && graphResult["memes"].is_array()) {
      for (auto &m : graphResult["memes"]) {
        if (!m.is_string())
          continue;
        ids.push_back(m.get<std::string>());
        if (ids.size() >= 64)
          break;
      }
    }
    if (ids.empty())
      return {};

    auto buildLexicalEmbeddings = [&]() -> std::vector<std::vector<float>> {
      std::vector<std::vector<float>> out;
      out.reserve(ids.size());
      for (auto &id : ids) {
        auto words = runtime->getMemeWords(id);
        std::ostringstream oss;
        oss << id;
        for (size_t i = 0; i < words.size() && i < 6; i++) {
          oss << ' ' << words[i];
        }
        out.push_back(textToMiniEmbedding(oss.str(), dim));
      }
      return out;
    };

    if (matrixCache_ && matrixCache_->enabled()) {
      std::ostringstream oss;
      oss << "graphEmb|d=" << dim << "|r=" << rounds << "|";
      for (size_t i = 0; i < ids.size(); i++) {
        if (i)
          oss << ",";
        oss << ids[i];
      }
      std::string key = sha1Hex(oss.str());
      std::vector<std::vector<float>> cached;
      if (matrixCache_->getMatrix(key, (int)ids.size(), dim, cached)) {
        return cached;
      }
      std::vector<std::vector<float>> out;
      if (auto rt = std::dynamic_pointer_cast<RuntimeState>(runtime)) {
        GraphTensorBridge bridge(&rt->kvm(), nullptr);
        auto base = bridge.computeNodeEmbeddings(ids, dim);
        out = rt->graph().messagePassingEmbeddings(ids, base, rounds, 0.65f,
                                                   0.35f);
      } else {
        out = buildLexicalEmbeddings();
      }
      matrixCache_->recordAndMaybeSet(key, out, 900, 3);
      return out;
    }
    if (auto rt = std::dynamic_pointer_cast<RuntimeState>(runtime)) {
      GraphTensorBridge bridge(&rt->kvm(), nullptr);
      auto base = bridge.computeNodeEmbeddings(ids, dim);
      return rt->graph().messagePassingEmbeddings(ids, base, rounds, 0.65f,
                                                  0.35f);
    }
    return buildLexicalEmbeddings();
  }

  static phoenix::inference::UnitQueryIO
  ccmEntryToUnitQuery(const phoenix::memory::CcmEntry &e) {
    if (!e.unitQuery.empty())
      return phoenix::inference::unitQueryFromRows(
          e.unitQuery, e.modality.empty() ? "unit" : e.modality);
    return phoenix::inference::unitQueryFromText(
        e.text, e.modality.empty() ? "text" : e.modality);
  }

  static void appendCcmEntryAsUnits(
      std::vector<phoenix::inference::UnitQueryIO> &dst,
      const phoenix::memory::CcmEntry &e) {
    if (!e.unitQuery.empty()) {
      phoenix::inference::appendUnitQuery(
          dst, phoenix::inference::unitQueryFromRows(
                   e.unitQuery, e.modality.empty() ? "unit" : e.modality));
      return;
    }
    phoenix::inference::appendUnitQueriesFromParagraphs(
        dst, e.text, e.modality.empty() ? "text" : e.modality);
  }

  /* A4/A5 (v10.1 io-decomp): the flag snapshot is thread-local and keyed by
     the config generation, so io.decomp.* (including graphWindow) is hot
     without a JSON lookup per packet. */
  static const phoenix::io::decomp::Config &ioDecompConfig() {
    return phoenix::io::decomp::live();
  }

  /* One banner per process so an isolated flag-on run proves the path was
     armed, while a flag-off run emits nothing (byte-identical legacy). */
  static void logIoDecompEnabledOnce() {
    const auto &cfg = ioDecompConfig();
    if (!cfg.enabled) return;
    static std::once_flag once;
    std::call_once(once, [&cfg]() {
      std::cout << "[io-decomp] enabled unitQueryDim=" << cfg.unitQueryDim
                << " maxHitsPerFrame=" << cfg.maxHitsPerFrame
                << " minWeight=" << cfg.minWeight
                << " graphRadius=" << cfg.graphRadius << std::endl;
    });
  }

public:

  /* ---- v10.1 meme producer v1: GatewayServer adapter over RuntimeBase ----
     Bind the producer's read-only source to the existing KVMStore/MemeGraph
     seams (no new store, no writes):
       word -> meme masses  RuntimeBase::mapWordsToMemes (alpha-conditioned)
       meme -> words        RuntimeBase::getMemeWords  (resolvability check)
       1-hop neighbours     RuntimeState::graph().buildWindow({id}, 1)
       prototype set        MemeGraph::getAllPoints + textToMiniEmbedding
                            (the same space as GraphTensorBridge, 045:34) */
  void configureMemeProducer() {
    const auto text = phoenix::memetic::loadTextMemeSettings();
    const auto signal = phoenix::memetic::loadSignalMemeSettings();
    if (!text.base.enabled && !signal.base.enabled) {
      phoenix::memetic::memeProducerService().clearForTest();
      return;
    }
    auto fns = std::make_shared<phoenix::memetic::MemeSourceFns>();
    fns->wordMemeMassesFn = [this](const std::string &word) {
      auto rt = activeRuntime();
      return rt ? rt->mapWordsToMemes({word})
                : std::unordered_map<std::string, double>{};
    };
    fns->memeWordsFn = [this](const std::string &memeId) {
      auto rt = activeRuntime();
      return rt ? rt->getMemeWords(memeId) : std::vector<std::string>{};
    };
    /* v2 specificity: raw KVMStore word->meme lattice + alpha numerator. */
    fns->wordMemeIdsFn = [this](const std::string &word) {
      auto rt = activeRuntime();
      auto *rs = rt ? dynamic_cast<RuntimeState *>(rt.get()) : nullptr;
      return rs ? rs->getWordMemeSetPublic(word) : std::vector<std::string>{};
    };
    fns->wordTfFn = [this](const std::string &memeId, const std::string &word) {
      auto rt = activeRuntime();
      auto *rs = rt ? dynamic_cast<RuntimeState *>(rt.get()) : nullptr;
      return rs ? rs->getWordTfPublic(memeId, word) : 0;
    };
    fns->memeNeighboursFn = [this](const std::string &memeId) {
      std::vector<std::pair<std::string, double>> out;
      auto rt = activeRuntime();
      auto *rs = rt ? dynamic_cast<RuntimeState *>(rt.get()) : nullptr;
      if (!rs) return out;
      auto win = rs->graph().buildWindow({memeId}, 1);
      auto it = win.index.find(memeId);
      if (it == win.index.end()) return out;
      const std::uint32_t row = it->second;
      for (std::uint32_t k = win.csr.rowPtr[row]; k < win.csr.rowPtr[row + 1];
           ++k) {
        const std::uint32_t col = win.csr.colIdx[k];
        if (col == row || col >= win.ids.size()) continue;
        out.emplace_back(win.ids[col],
                         static_cast<double>(win.csr.values[k]));
      }
      return out;
    };
    fns->listMemeIdsFn = [this](std::size_t limit) {
      std::vector<std::string> ids;
      auto rt = activeRuntime();
      auto *rs = rt ? dynamic_cast<RuntimeState *>(rt.get()) : nullptr;
      if (!rs) return ids;
      ids = rs->graph().getAllPoints();
      if (limit > 0 && ids.size() > limit) ids.resize(limit);
      return ids;
    };
    fns->memePrototypeFn = [this](const std::string &memeId, std::size_t dim) {
      std::vector<float> out;
      auto rt = activeRuntime();
      if (!rt) return out;
      std::string joined;
      for (const auto &w : rt->getMemeWords(memeId)) {
        if (!joined.empty()) joined.push_back(' ');
        joined += w;
      }
      if (joined.empty()) return out;
      auto emb = textToMiniEmbedding(joined, static_cast<int>(dim));
      return emb.size() == dim ? emb : out;
    };
    phoenix::memetic::memeProducerService().configure(text, signal, fns);
    /* Memetic delivery guard (doc/v10.1/memetic_application_20261217.md):
       with the defaults (send128=false, unitQueryDim=128) the 128-d memeSet
       rows are dropped by the split dispatch, and the signal producer emits
       0 hits on 4096-d matrix rows.  Make those silent incompatibilities
       visible at startup.  Pure check; dispatch decisions unchanged. */
    {
      const auto ioCfg = phoenix::io::decomp::load();
      const int nEmbd = phoenix::resolveConfig<int>(
          "main.inference.llamaEmbDim", 4096, "AI_LLAMA_EMB_DIM");
      const bool send128 = phoenix::resolveConfig<bool>(
          "io.decomp.send128", false, "AI_IO_DECOMP_SEND128");
      const auto guard = phoenix::io::decomp::guardMemeDelivery(
          text.base.enabled || signal.base.enabled, signal.base.enabled,
          ioCfg.enabled, ioCfg.unitQueryDim, nEmbd, send128,
          static_cast<int>(signal.prototypeDim));
      std::cout << "[io-decomp] guard " << guard.summary() << std::endl;
      for (const auto &w : guard.warnings)
        std::cout << "[io-decomp] guard-warning: " << w << std::endl;
    }
  }

private:

  /* Run producer #1/#2 on a unit that has text and/or a signal matrix.
     `scope` (mission id) enables the per-mission tick counter log + the bounded
     FrameMemeSet artifact; empty scope keeps the unit-only behaviour.
     Returns true when a non-empty memeSet was written. */
  static bool enrichUnitWithMemeSet(phoenix::multimodal::SemanticUnit &u,
                                    const std::string &scope = std::string()) {
    auto &svc = phoenix::memetic::memeProducerService();
    if (!svc.enabled()) return false;
    if (!u.memeSet.empty()) return true;
    phoenix::memetic::SignalMatrixView view;
    if (!u.unitQuerySequence.empty() &&
        !u.unitQuerySequence.front().empty()) {
      view.rows = u.unitQuerySequence;
      view.dim = view.rows.front().size();
      view.modality = phoenix::multimodal::modalityToString(u.modality);
      view.timeMs = static_cast<std::int64_t>(u.timestampMs);
    }
    phoenix::memetic::TextCompanion text;
    text.prompt = u.content;
    auto meta = [&](const char *k) {
      auto it = u.metadata.find(k);
      return it == u.metadata.end() ? std::string() : it->second;
    };
    text.transcript = meta("transcript");
    text.caption = meta("caption");
    text.labels = meta("labels");
    text.sourceConfidence = u.confidence > 0.0f ? u.confidence : 1.0;
    bool usedText = false;
    bool usedSignal = false;
    auto set = svc.produce(view, text, &usedText, &usedSignal, scope);
    if (set.empty()) return false;
    u.memeSet = std::move(set);
    return true;
  }

  static phoenix::inference::UnitQueryIO
  semanticUnitToUnitQuery(const phoenix::multimodal::SemanticUnit &u) {
    const std::string mod = phoenix::multimodal::modalityToString(u.modality);
    /* Rows path always wins (matrix channel landed first). */
    if (!u.unitQuerySequence.empty())
      return phoenix::inference::unitQueryFromRows(u.unitQuerySequence, mod);
    /* Producer v1: text units become meme sets before the context build. */
    phoenix::multimodal::SemanticUnit enriched;
    const phoenix::multimodal::SemanticUnit *src = &u;
    if (u.memeSet.empty() &&
        phoenix::memetic::memeProducerService().enabled()) {
      enriched = u;
      if (enrichUnitWithMemeSet(enriched)) src = &enriched;
    }
    logIoDecompEnabledOnce();
    /* A4 fallback: ONE injection per fused frame, never per extractor. */
    {
      const auto &cfg = ioDecompConfig();
      const std::size_t dim =
          static_cast<std::size_t>(std::max(1, cfg.unitQueryDim));
      std::vector<std::vector<float>> memeRows;
      if (phoenix::inference::unitRowsFromMemeSetFallback(
              {}, src->memeSet, cfg.enabled, dim, memeRows)) {
        std::cout << "[io-decomp] unit-rows from memeSet n="
                  << src->memeSet.size() << " dim=" << cfg.unitQueryDim
                  << std::endl;
        return phoenix::inference::unitQueryFromRows(std::move(memeRows), mod);
      }
    }
    if (!src->semanticVector.empty())
      return phoenix::inference::unitQueryFromRows({src->semanticVector}, mod);
    return phoenix::inference::unitQueryFromText(src->content, mod);
  }

  static void appendSemanticUnitAsUnits(
      std::vector<phoenix::inference::UnitQueryIO> &dst,
      const phoenix::multimodal::SemanticUnit &u) {
    const std::string mod = phoenix::multimodal::modalityToString(u.modality);
    if (!u.unitQuerySequence.empty()) {
      phoenix::inference::appendUnitQuery(
          dst, phoenix::inference::unitQueryFromRows(u.unitQuerySequence, mod));
      return;
    }
    phoenix::multimodal::SemanticUnit enriched;
    const phoenix::multimodal::SemanticUnit *src = &u;
    if (u.memeSet.empty() &&
        phoenix::memetic::memeProducerService().enabled()) {
      enriched = u;
      if (enrichUnitWithMemeSet(enriched)) src = &enriched;
    }
    logIoDecompEnabledOnce();
    {
      const auto &cfg = ioDecompConfig();
      const std::size_t dim =
          static_cast<std::size_t>(std::max(1, cfg.unitQueryDim));
      std::vector<std::vector<float>> memeRows;
      if (phoenix::inference::unitRowsFromMemeSetFallback(
              {}, src->memeSet, cfg.enabled, dim, memeRows)) {
        std::cout << "[io-decomp] unit-rows from memeSet n="
                  << src->memeSet.size() << " dim=" << cfg.unitQueryDim
                  << std::endl;
        phoenix::inference::appendUnitQuery(
            dst, phoenix::inference::unitQueryFromRows(std::move(memeRows), mod));
        return;
      }
    }
    if (!src->semanticVector.empty()) {
      phoenix::inference::appendUnitQuery(
          dst, phoenix::inference::unitQueryFromRows({src->semanticVector}, mod));
      return;
    }
    phoenix::inference::appendUnitQueriesFromParagraphs(dst, src->content, mod);
  }

  json buildUnitPipelineOptions(
      const json &graphResult,
      const std::vector<phoenix::inference::UnitQueryIO> &memoryPackets,
      const std::vector<phoenix::inference::UnitQueryIO> &gnnPacketsIn,
      const std::string &instanceKey, bool lowPriority, const json &baseOpts) {
    json opts = baseOpts.is_object() ? baseOpts : json::object();
    opts["unitPipeline"] =
        phoenix::cfgOr<bool>("main.inference.unitPipeline", true);
    opts["useNativeCompletion"] =
        phoenix::cfgOr<bool>("llama.useNativeCompletion", false);
    opts["loop_mode"] =
        phoenix::cfgOr<std::string>("main.inference.loopMode", "unit");
    opts["feedback_mode"] =
        phoenix::cfgOr<std::string>("main.inference.feedbackMode", "dec_enc");
    opts["autoFeedbackFallback"] =
        phoenix::cfgOr<bool>("main.inference.autoFeedbackFallback", true);
    const float memW = static_cast<float>(
        phoenix::cfgOr<double>("main.inference.memoryWeight", 1.0));
    const float gnnW = static_cast<float>(
        phoenix::cfgOr<double>("main.inference.gnnWeight", 1.0));
    const bool memArmed = phoenix::inference::moduleArmed(
        phoenix::cfgOr<bool>("main.inference.memoryEnabled", true) &&
            !config_.disableContextModule,
        memW);
    const bool gnnArmed = phoenix::inference::moduleArmed(
        phoenix::cfgOr<bool>("main.inference.gnnEnabled", true) &&
            !config_.disableGnnModule,
        gnnW);
    opts["memoryEnabled"] = memArmed;
    opts["gnnEnabled"] = gnnArmed;
    if (memArmed)
      opts["memoryWeight"] = memW;
    else
      opts.erase("memoryWeight");
    if (gnnArmed)
      opts["gnnWeight"] = gnnW;
    else
      opts.erase("gnnWeight");
    {
      const int ngram = phoenix::cfgOr<int>("main.inference.ngramMerge", 2);
      const int prot =
          phoenix::cfgOr<int>("main.inference.ngramProtectLast", 16);
      opts["ngram_merge"] = ngram;
      opts["ngram_protect_last"] = prot;
      const bool packOn =
          phoenix::cfgOr<bool>("main.inference.packPrompt", false);
      opts["pack_prompt"] = packOn;
      if (packOn && ngram >= 2)
        opts["group_n"] = ngram;
      else
        opts.erase("group_n");
      if (phoenix::cfgOr<bool>("llama.parallelDecode.enabled", false)) {
        int npar = phoenix::cfgOr<int>("llama.parallelDecode.N", 4);
        if (npar < 2) npar = 2;
        if (npar > 8) npar = 8;
        opts["n_parallel"] = npar;
        opts["parallel_mode"] = phoenix::cfgOr<std::string>(
            "llama.parallelDecode.mode", std::string("jacobi"));
      }
      if (phoenix::cfgOr<bool>("runtime_opt.speculative.enabled", false))
        opts["speculative"] = true;
      const int ragCap = phoenix::cfgOr<int>("main.inference.ragMixCap", 256);
      opts["rag_mix_cap"] = ragCap;
      opts["leftover_beta"] =
          phoenix::cfgOr<double>("main.inference.leftoverBeta", 0.08);
      opts["leftover_k"] = phoenix::cfgOr<int>("main.inference.leftoverK", 8);
    }
    opts["lowPriority"] = lowPriority;
    opts["id_slot"] = 0;
    opts["skipGraphContext"] = true;
    if (!lowPriority) {
      /* Shared leftover tokens on --parallel 1 carried the previous
         session's canary into the next chat. Interactive asks start clean.
         cache_prompt must also be off: leftover_beta=0 only disables
         intra-generate softmax mix; slot0 KV reuse is what leaked
         SCOPECANARY-CHAT-* at soak maxTokens=80. */
      opts["leftover_beta"] = 0.0;
      opts["leftover_k"] = 0;
      opts["cache_prompt"] = false;
      /* Cognition RAG mix still carried foreign canaries into the
         80-token path after leftover_beta=0. Interactive asks do not
         share the previous session's memory/GNN residual. */
      opts["rag_beta"] = 0.0;
      opts.erase("memory_units");
      opts.erase("gnn_units");
      opts["memoryEnabled"] = false;
      opts["gnnEnabled"] = false;
    }
    /* Memory/GNN stay off the causal stream. llama /phx/generate mixes
       them as a second RAG stream (residual on embeddings). */
    opts.erase("memory_units");
    opts.erase("context_content");
    opts.erase("gnn_content");
    std::vector<phoenix::inference::UnitQueryIO> mem = memoryPackets;
    std::vector<phoenix::inference::UnitQueryIO> gnn = gnnPacketsIn;
    if (gnn.empty() && graphResult.is_object()) {
      const std::string gr = graphResult.value("reply", std::string());
      if (!gr.empty())
        phoenix::inference::appendUnitQueriesFromParagraphs(gnn, gr, "text");
    }
    if (memArmed && lowPriority) {
      const auto arr = phoenix::inference::unitQueryListToJson(mem);
      if (!arr.empty())
        opts["context_units"] = arr;
      else
        opts.erase("context_units");
      /* v10.1: proves media unit rows reached the unit-pipeline assembly. */
      size_t matrixRows = 0;
      size_t matrixDim = 0;
      for (const auto &p : mem) {
        matrixRows += p.rows.size();
        if (!p.rows.empty()) matrixDim = p.rows.front().size();
      }
      if (matrixRows > 0)
        std::cout << "[unit-pipeline] context_units packets=" << arr.size()
                  << " rows=" << matrixRows << " dim=" << matrixDim
                  << std::endl;
    } else {
      opts.erase("context_units");
    }
    if (gnnArmed && lowPriority) {
      const auto arr = phoenix::inference::unitQueryListToJson(gnn);
      if (!arr.empty())
        opts["gnn_units"] = arr;
      else
        opts.erase("gnn_units");
    } else {
      opts.erase("gnn_units");
    }
    (void)instanceKey;
    return opts;
  }

  nlohmann::json buildMissionGraphResult(const std::string &goal) const {
    nlohmann::json out = nlohmann::json::object();
    if (goal.empty())
      return out;
    try {
      auto controller = pool_ ? pool_->getActive() : nullptr;
      if (!controller)
        return out;
      json body;
      body["text"] = goal;
      body["disableAddon"] = true;
      body["graphMode"] = "chain";
      out = controller->respond(body);
    } catch (...) {
    }
    return out;
  }

  json dispatchLegacyTransformerChat(
      const std::string &text, const std::string &graphContext,
      const std::vector<std::vector<float>> &graphEmb, int maxTokens,
      const json &inferenceOptions) {
    const bool transformerEnabled =
        phoenix::cfgOr<bool>("partial_cache.transformerEnabled", false);
    const auto backend = phoenix::inference::resolveLegacyBackend(
        config_.transformerBackend, transformerEnabled,
        /* tinyllama not on main infer path */ false);
    if (backend == phoenix::inference::LegacyBackend::DeprecatedNativeTransformer) {
      std::lock_guard<std::mutex> lock(transformerMu_);
      std::string memErr;
      if (!preInferenceMemoryCheck(memErr))
        return json{{"ok", false}, {"error", memErr}};
      auto reply = transformer_.chat(text, graphContext, graphEmb, maxTokens);
      postInferenceMemoryTrim();
      return reply;
    }
    json opts = inferenceOptions.is_object() ? inferenceOptions : json::object();
    json graphResult = json::object();
    std::vector<phoenix::inference::UnitQueryIO> gnnPkts;
    if (!graphEmb.empty())
      phoenix::inference::appendUnitQuery(
          gnnPkts, phoenix::inference::unitQueryFromRows(graphEmb, "unit"));
    if (!graphContext.empty())
      phoenix::inference::appendUnitQueriesFromParagraphs(gnnPkts, graphContext);
    opts = buildUnitPipelineOptions(graphResult, {}, gnnPkts,
                                    "legacy-transformer", false, opts);
    return chatWithLlamaCpp(text, graphContext, maxTokens, opts);
  }

  std::vector<transformer::TrainSample> parseTrainSamples(const json &payload) {
    std::vector<transformer::TrainSample> samples;
    if (!payload.contains("samples") || !payload["samples"].is_array())
      return samples;
    for (auto &s : payload["samples"]) {
      if (!s.is_object())
        continue;
      transformer::TrainSample sample;
      bool cleanedInput = false;
      bool cleanedTarget = false;
      bool cleanedGraph = false;
      sample.input = sanitizeInputText(s.value("input", ""), cleanedInput);
      sample.target = sanitizeInputText(s.value("target", ""), cleanedTarget);
      sample.graph = sanitizeInputText(s.value("graph", ""), cleanedGraph);
      if (cleanedInput || cleanedTarget || cleanedGraph)
        cleanedSampleCount_.fetch_add(1, std::memory_order_relaxed);
      if (sample.input.empty() || sample.target.empty())
        continue;
      samples.push_back(std::move(sample));
    }
    return samples;
  }

  std::vector<std::string>
  deriveGnnStyleKeywords(const std::string &text,
                         size_t maxKeywords = 8) const {
    std::vector<std::string> out;
    auto runtime = activeRuntime();
    if (!runtime)
      return out;

    auto words = tokenizeKeepingStops(text);
    if (words.empty())
      return out;

    auto seeds = runtime->mapWordsToMemes(words);
    std::vector<std::pair<std::string, double>> rankedSeeds(seeds.begin(),
                                                            seeds.end());
    std::sort(rankedSeeds.begin(), rankedSeeds.end(),
              [](const auto &a, const auto &b) { return a.second > b.second; });

    std::unordered_set<std::string> seen;
    for (const auto &seed : rankedSeeds) {
      auto linked = runtime->getMemeWords(seed.first);
      for (const auto &w : linked) {
        std::string kw = trimCopy(w);
        if (kw.size() < 2 || kw.size() > 24)
          continue;
        if (seen.insert(kw).second)
          out.push_back(kw);
        if (out.size() >= maxKeywords)
          return out;
      }
    }

    for (const auto &w : words) {
      std::string kw = trimCopy(w);
      if (kw.size() < 2 || kw.size() > 24)
        continue;
      if (seen.insert(kw).second)
        out.push_back(kw);
      if (out.size() >= maxKeywords)
        break;
    }
    return out;
  }

  json
  buildExternalStyleFeatures(const std::string &text,
                             const std::vector<std::string> &keywords) const {
    static const std::unordered_set<std::string> positiveLex = {
        "good",    "great",  "excellent", "clear",        "smart",
        "helpful", "fast",   "friendly",  "professional", "confident",
        "precise", "stable", "strong",    "clean"};
    static const std::unordered_set<std::string> negativeLex = {
        "bad",  "poor",   "slow",  "confused", "messy",   "unclear", "angry",
        "rude", "broken", "error", "fail",     "failure", "chaotic", "weak"};

    std::unordered_set<std::string> normalizedKeywords;
    normalizedKeywords.reserve(keywords.size());
    for (const auto &kwRaw : keywords) {
      std::string kw = trimCopy(kwRaw);
      if (kw.empty())
        continue;
      std::transform(kw.begin(), kw.end(), kw.begin(), [](unsigned char c) {
        return static_cast<char>(std::tolower(c));
      });
      normalizedKeywords.insert(kw);
    }

    auto words = tokenize(text);
    size_t keywordHits = 0;
    size_t posHits = 0;
    size_t negHits = 0;
    for (auto w : words) {
      std::transform(w.begin(), w.end(), w.begin(), [](unsigned char c) {
        return static_cast<char>(std::tolower(c));
      });
      if (normalizedKeywords.find(w) != normalizedKeywords.end())
        keywordHits++;
      if (positiveLex.find(w) != positiveLex.end())
        posHits++;
      if (negativeLex.find(w) != negativeLex.end())
        negHits++;
    }

    size_t punctuationCount = 0;
    for (unsigned char ch : text) {
      if (std::ispunct(ch))
        punctuationCount++;
    }

    const double tokenCount = static_cast<double>(words.size());
    const double keywordDensity =
        tokenCount > 0.0 ? static_cast<double>(keywordHits) / tokenCount : 0.0;

    const double sentiDen = static_cast<double>(posHits + negHits);
    double sentiment = 0.0;
    if (sentiDen > 0.0) {
      sentiment =
          (static_cast<double>(posHits) - static_cast<double>(negHits)) /
          sentiDen;
    }

    const double textLen = static_cast<double>(text.size());
    const double punctuationDensity =
        textLen > 0.0 ? static_cast<double>(punctuationCount) / textLen : 0.0;

    return json{
        {"keywordDensity", std::clamp(keywordDensity, 0.0, 1.0)},
        {"sentiment", std::clamp(sentiment, -1.0, 1.0)},
        {"punctuationDensity", std::clamp(punctuationDensity, 0.0, 1.0)}};
  }

  json buildExternalStyleTrainPayload(
      bool usingBitNet, const json &payload, const std::string &text,
      double observedAlign, const std::vector<std::string> &keywords) const {
    json features = buildExternalStyleFeatures(text, keywords);
    double graphEdgeWeight = payload.value(
        "graphEdgeWeight",
        payload.value("edgeWeight", payload.value("avgEdgeWeight", 0.0)));
    double graphResidual = payload.value(
        "graphResidual",
        payload.value("residual", payload.value("avgResidual", 0.0)));
    graphEdgeWeight = std::clamp(graphEdgeWeight, 0.0, 1.0);
    graphResidual = std::clamp(graphResidual, 0.0, 1.0);
    return json{
        {"provider", usingBitNet ? "bitnet" : "llamacpp"},
        {"model", usingBitNet ? config_.bitnetModel : config_.llamaCppModel},
        {"text", text},
        {"style",
         trimCopy(payload.value(
             "style",
             payload.value("persona", payload.value("styleProfile", ""))))},
        {"targetAlign",
         payload.value("targetAlign", payload.value("styleTargetAlign", 0.85))},
        {"observedAlign", payload.value("observedAlign", observedAlign)},
        {"lossScale", payload.value("lossScale", 1.0)},
        {"styleKeywords", keywords},
        {"features", features},
        {"keywordDensity", features.value("keywordDensity", 0.0)},
        {"sentiment", features.value("sentiment", 0.0)},
        {"punctuationDensity", features.value("punctuationDensity", 0.0)},
        {"graphEdgeWeight", graphEdgeWeight},
        {"graphResidual", graphResidual}};
  }

  std::vector<std::string> parseStyleKeywords(const json &payload,
                                              const std::string &text) const {
    std::vector<std::string> keywords;
    if (payload.contains("styleKeywords") &&
        payload["styleKeywords"].is_array()) {
      for (const auto &it : payload["styleKeywords"]) {
        if (it.is_string()) {
          std::string kw = trimCopy(it.get<std::string>());
          if (!kw.empty())
            keywords.push_back(kw);
        }
        if (keywords.size() >= 8)
          break;
      }
    }
    if (keywords.empty())
      keywords = deriveGnnStyleKeywords(text, 8);
    return keywords;
  }

  json postExternalStyleTrainStep(const std::string &provider,
                                  const std::string &baseUrl,
                                  const std::string &model, int timeoutMs,
                                  const json &payload) const {
    json out = json::object();
    out["provider"] = provider;
    out["ok"] = false;
    try {
      std::string endpoint = trimCopy(baseUrl);
      if (endpoint.empty())
        endpoint = provider == "bitnet" ? "http://127.0.0.1:8090"
                                        : "http://127.0.0.1:8080";
      auto client = drogon::HttpClient::newHttpClient(endpoint);
      if (!client) {
        out["error"] = provider + " client init failed";
        return out;
      }

      auto callPath = [&](const std::string &path) -> json {
        json ret = json::object();
        auto req = drogon::HttpRequest::newHttpRequest();
        req->setMethod(drogon::Post);
        req->setPath(path);
        req->setContentTypeCode(drogon::CT_APPLICATION_JSON);
        req->setBody(payload.dump());

        std::promise<std::pair<drogon::ReqResult, drogon::HttpResponsePtr>>
            promise;
        auto future = promise.get_future();
        client->sendRequest(req,
                            [&promise](drogon::ReqResult result,
                                       const drogon::HttpResponsePtr &resp) {
                              try {
                                promise.set_value({result, resp});
                              } catch (...) {
                              }
                            });

        if (future.wait_for(std::chrono::milliseconds(
                std::max(1000, timeoutMs))) != std::future_status::ready) {
          ret["ok"] = false;
          ret["timeout"] = true;
          ret["error"] = provider + " style train timeout";
          return ret;
        }

        auto pair = future.get();
        auto reqResult = pair.first;
        auto resp = pair.second;
        if (reqResult != drogon::ReqResult::Ok || !resp) {
          ret["ok"] = false;
          ret["error"] = provider + " style train request failed";
          return ret;
        }
        ret["status"] = (int)resp->statusCode();
        if (resp->statusCode() < 200 || resp->statusCode() >= 300) {
          ret["ok"] = false;
          ret["error"] = provider + " style train bad status";
          return ret;
        }

        json doc = json::parse(resp->getBody(), nullptr, false);
        if (doc.is_discarded()) {
          ret["ok"] = false;
          ret["error"] = provider + " style train invalid json";
          return ret;
        }
        ret["ok"] = true;
        ret["result"] = doc;
        return ret;
      };

      json first = callPath("/api/style/adapter/train_step");
      if (first.value("ok", false))
        return first;

      int firstStatus = first.value("status", 0);
      if (firstStatus == 404 || firstStatus == 405 || firstStatus == 0) {
        json second = callPath("/v1/style/adapter/train_step");
        if (second.value("ok", false))
          return second;
        second["fallback"] = "tried";
        return second;
      }
      return first;
    } catch (const std::exception &e) {
      out["error"] = e.what();
      return out;
    } catch (...) {
      out["error"] = provider + " style train unknown error";
      return out;
    }
  }

  void dispatchExternalStyleTrainStep(const std::string &backendMode,
                                      const json &payload,
                                      const std::string &text,
                                      double gnnAlign) {
    if (!config_.externalBackendStyleSim)
      return;
    std::string mode = trimCopy(backendMode);
    std::transform(mode.begin(), mode.end(), mode.begin(), [](unsigned char c) {
      return static_cast<char>(std::tolower(c));
    });
    bool usingLlamaCpp =
        (mode == "llamacpp" || mode == "llama.cpp" || mode == "llama_cpp");
    bool usingBitNet = (mode == "bitnet");
    if (!usingLlamaCpp && !usingBitNet)
      return;

    std::vector<std::string> keywords = parseStyleKeywords(payload, text);
    json trainPayload = buildExternalStyleTrainPayload(
        usingBitNet, payload, text, gnnAlign, keywords);

    json trainResp =
        usingBitNet
            ? postExternalStyleTrainStep(
                  "bitnet", config_.bitnetBaseUrl, config_.bitnetModel,
                  config_.bitnetRequestTimeoutMs, trainPayload)
            : postExternalStyleTrainStep(
                  "llamacpp", config_.llamaCppBaseUrl, config_.llamaCppModel,
                  config_.llamaCppRequestTimeoutMs, trainPayload);
    if (!trainResp.value("ok", false) && logger_.enabled()) {
      logger_.log(
          LoggerCXX::Type::WARNING,
          std::string("external style train dispatch failed provider=") +
              (usingBitNet ? "bitnet" : "llamacpp") +
              " error=" + trainResp.value("error", std::string("unknown")));
    }
  }

  bool isExternalBackendMode(std::string mode) const {
    mode = trimCopy(mode);
    std::transform(mode.begin(), mode.end(), mode.begin(), [](unsigned char c) {
      return static_cast<char>(std::tolower(c));
    });
    return mode == "llamacpp" || mode == "llama.cpp" || mode == "llama_cpp" ||
           mode == "bitnet";
  }

  json bridgeLearnerResultToExternalBackend(const std::string &learner,
                                            const std::string &backendMode,
                                            const json &requestBody,
                                            const json &learnerResult) {
    std::string mode = trimCopy(backendMode);
    std::transform(mode.begin(), mode.end(), mode.begin(), [](unsigned char c) {
      return static_cast<char>(std::tolower(c));
    });
    bool usingLlamaCpp =
        (mode == "llamacpp" || mode == "llama.cpp" || mode == "llama_cpp");
    bool usingBitNet = (mode == "bitnet");
    if (!usingLlamaCpp && !usingBitNet) {
      return json{{"applied", false}, {"reason", "non-external-backend"}};
    }

    std::vector<std::pair<std::string, double>> trainItems;
    if (learnerResult.contains("evals") && learnerResult["evals"].is_array()) {
      for (const auto &it : learnerResult["evals"]) {
        std::string text = trimCopy(it.value("reply", ""));
        if (text.empty())
          continue;
        trainItems.push_back(
            {text, std::clamp(it.value("score", 0.0), 0.0, 1.0)});
        if (trainItems.size() >= 24)
          break;
      }
    }
    if (trainItems.empty() && learnerResult.contains("rounds") &&
        learnerResult["rounds"].is_array()) {
      for (const auto &round : learnerResult["rounds"]) {
        auto results = round.value("results", json::array());
        if (!results.is_array())
          continue;
        for (const auto &item : results) {
          std::string text = trimCopy(item.value("text", ""));
          if (text.empty())
            continue;
          trainItems.push_back(
              {text, std::clamp(item.value("quality", 0.0), 0.0, 1.0)});
          if (trainItems.size() >= 24)
            break;
        }
        if (trainItems.size() >= 24)
          break;
      }
    }
    if (trainItems.empty() && requestBody.contains("samples") &&
        requestBody["samples"].is_array()) {
      double align = 0.5;
      if (learnerResult.contains("best") && learnerResult["best"].is_object())
        align = std::clamp(learnerResult["best"].value("avgQuality", 0.5), 0.0,
                           1.0);
      for (const auto &s : requestBody["samples"]) {
        if (!s.is_string())
          continue;
        std::string text = trimCopy(s.get<std::string>());
        if (text.empty())
          continue;
        trainItems.push_back({text, align});
        if (trainItems.size() >= 24)
          break;
      }
    }

    if (trainItems.empty()) {
      return json{{"applied", false}, {"reason", "no-train-items"}};
    }

    json stats = json{{"applied", true},
                      {"learner", learner},
                      {"provider", usingBitNet ? "bitnet" : "llamacpp"},
                      {"steps", 0},
                      {"ok", 0},
                      {"failed", 0},
                      {"errors", json::array()}};

    const int maxThreads = std::max(1, config_.inferWorkers);
    const int threadCount =
        std::max(1, std::min<int>(maxThreads, (int)trainItems.size()));
    stats["threads"] = threadCount;

    std::atomic<size_t> index{0};
    std::atomic<int> stepCount{0};
    std::atomic<int> okCount{0};
    std::atomic<int> failCount{0};
    std::mutex errMu;
    std::vector<std::string> errors;

    auto worker = [&]() {
      while (true) {
        size_t i = index.fetch_add(1);
        if (i >= trainItems.size())
          return;

        const std::string &text = trainItems[i].first;
        const double observed = trainItems[i].second;
        json merged = requestBody;
        merged["style"] = learner;
        merged["lossScale"] = requestBody.value("lossScale", 1.0);
        merged["targetAlign"] = requestBody.value("targetAlign", 0.85);
        merged["observedAlign"] = observed;
        merged["learner"] = learner;
        merged["source"] = "learning-bridge";
        if (learnerResult.contains("best") &&
            learnerResult["best"].is_object()) {
          merged["graphEdgeWeight"] =
              learnerResult["best"].value("edgeWeight", 0.0);
          merged["graphResidual"] =
              learnerResult["best"].value("avgResidual", 0.0);
        } else {
          merged["graphEdgeWeight"] = learnerResult.value("avgEdgeWeight", 0.0);
          merged["graphResidual"] = learnerResult.value(
              "avgResidual", learnerResult.value("residual", 0.0));
        }

        auto keywords = parseStyleKeywords(merged, text);
        auto trainPayload = buildExternalStyleTrainPayload(
            usingBitNet, merged, text, observed, keywords);
        trainPayload["learningBridge"] = json{{"learner", learner},
                                              {"backend", mode},
                                              {"groupProc", isGroupProc()}};

        json step =
            usingBitNet
                ? postExternalStyleTrainStep(
                      "bitnet", config_.bitnetBaseUrl, config_.bitnetModel,
                      config_.bitnetRequestTimeoutMs, trainPayload)
                : postExternalStyleTrainStep(
                      "llamacpp", config_.llamaCppBaseUrl,
                      config_.llamaCppModel, config_.llamaCppRequestTimeoutMs,
                      trainPayload);

        stepCount.fetch_add(1);
        if (step.value("ok", false)) {
          okCount.fetch_add(1);
        } else {
          failCount.fetch_add(1);
          std::lock_guard<std::mutex> lock(errMu);
          errors.push_back(step.value("error", std::string("unknown")));
        }
      }
    };

    std::vector<std::thread> threads;
    threads.reserve((size_t)threadCount);
    for (int i = 0; i < threadCount; i++) {
      threads.emplace_back(worker);
    }
    for (auto &t : threads) {
      if (t.joinable())
        t.join();
    }

    stats["steps"] = stepCount.load();
    stats["ok"] = okCount.load();
    stats["failed"] = failCount.load();
    for (const auto &e : errors)
      stats["errors"].push_back(e);

    return stats;
  }

  bool parseBoundedInt64(const json &payload, const char *key, int64_t minValue,
                         int64_t maxValue, int64_t &out, std::string &err,
                         bool required = false) const {
    if (!payload.contains(key)) {
      if (required) {
        err = std::string(key) + " required";
        return false;
      }
      return true;
    }
    const auto &v = payload[key];
    if (!(v.is_number_integer() || v.is_number_unsigned())) {
      err = std::string(key) + " must be integer";
      return false;
    }
    int64_t parsed = 0;
    try {
      parsed = v.get<int64_t>();
    } catch (...) {
      err = std::string(key) + " out of int64 range";
      return false;
    }
    if (parsed < minValue || parsed > maxValue) {
      std::ostringstream oss;
      oss << key << " out of range [" << minValue << ", " << maxValue << "]";
      err = oss.str();
      return false;
    }
    out = parsed;
    return true;
  }

  uint64_t currentRssBytes() const {
    auto mem = getMemoryUsage();
    if (mem.contains("rss") && mem["rss"].is_number_integer()) {
      return (uint64_t)std::max<int64_t>(0, mem["rss"].get<int64_t>());
    }
    return 0;
  }

  json trainMonitorToJson(const TrainMonitorState &s) const {
    auto toMB = [](uint64_t bytes) { return (double)bytes / 1024.0 / 1024.0; };
    int64_t elapsedMs = 0;
    if (s.startedAtMs > 0) {
      int64_t endMs =
          s.running ? nowEpochMs()
                    : (s.finishedAtMs > 0 ? s.finishedAtMs : s.updatedAtMs);
      elapsedMs = std::max<int64_t>(0, endMs - s.startedAtMs);
    }
    return json{{"id", s.id},
                {"running", s.running},
                {"ok", s.ok},
                {"route", s.route},
                {"stage", s.stage},
                {"error", s.error},
                {"startedAtMs", s.startedAtMs},
                {"updatedAtMs", s.updatedAtMs},
                {"finishedAtMs", s.finishedAtMs},
                {"elapsedMs", elapsedMs},
                {"rssBefore", s.rssBefore},
                {"rssPeak", s.rssPeak},
                {"rssAfter", s.rssAfter},
                {"rssBeforeMB", toMB(s.rssBefore)},
                {"rssPeakMB", toMB(s.rssPeak)},
                {"rssAfterMB", toMB(s.rssAfter)},
                {"docs", s.docs},
                {"processedDocs", s.processedDocs},
                {"samples", s.samples},
                {"chars", s.chars},
                {"request", s.requestSummary},
                {"result", s.resultSummary}};
  }

  uint64_t beginTrainMonitor(const std::string &route,
                             const json &requestSummary) {
    std::lock_guard<std::mutex> lock(trainMonitorMu_);
    trainMonitorSeq_ += 1;
    trainMonitorActive_ = TrainMonitorState{};
    trainMonitorActive_.id = trainMonitorSeq_;
    trainMonitorActive_.running = true;
    trainMonitorActive_.route = route;
    trainMonitorActive_.stage = "started";
    trainMonitorActive_.startedAtMs = nowEpochMs();
    trainMonitorActive_.updatedAtMs = trainMonitorActive_.startedAtMs;
    trainMonitorActive_.requestSummary = requestSummary;
    trainMonitorActive_.rssBefore = currentRssBytes();
    trainMonitorActive_.rssPeak = trainMonitorActive_.rssBefore;
    return trainMonitorActive_.id;
  }

  void touchTrainMonitor(const std::string &stage, uint64_t docs,
                         uint64_t processedDocs, uint64_t samples,
                         uint64_t chars, const std::string &error = "") {
    std::lock_guard<std::mutex> lock(trainMonitorMu_);
    if (!trainMonitorActive_.running)
      return;
    trainMonitorActive_.stage = stage;
    trainMonitorActive_.updatedAtMs = nowEpochMs();
    trainMonitorActive_.docs = docs;
    trainMonitorActive_.processedDocs = processedDocs;
    trainMonitorActive_.samples = samples;
    trainMonitorActive_.chars = chars;
    if (!error.empty())
      trainMonitorActive_.error = error;
    uint64_t rss = currentRssBytes();
    trainMonitorActive_.rssPeak = std::max(trainMonitorActive_.rssPeak, rss);
  }

  void finishTrainMonitor(bool ok, const json &resultSummary,
                          const std::string &error = "") {
    std::lock_guard<std::mutex> lock(trainMonitorMu_);
    if (!trainMonitorActive_.running)
      return;
    trainMonitorActive_.running = false;
    trainMonitorActive_.ok = ok;
    trainMonitorActive_.finishedAtMs = nowEpochMs();
    trainMonitorActive_.updatedAtMs = trainMonitorActive_.finishedAtMs;
    trainMonitorActive_.resultSummary = resultSummary;
    if (!error.empty())
      trainMonitorActive_.error = error;
    trainMonitorActive_.rssAfter = currentRssBytes();
    trainMonitorActive_.rssPeak =
        std::max(trainMonitorActive_.rssPeak, trainMonitorActive_.rssAfter);
    trainMonitorHistory_.push_front(trainMonitorToJson(trainMonitorActive_));
    while (trainMonitorHistory_.size() > 24)
      trainMonitorHistory_.pop_back();
  }

  json getTrainMonitorStats() {
    std::lock_guard<std::mutex> lock(trainMonitorMu_);
    json history = json::array();
    for (const auto &item : trainMonitorHistory_)
      history.push_back(item);
    return json{{"active", trainMonitorToJson(trainMonitorActive_)},
                {"history", history}};
  }

  void resetTrainMonitor() {
    std::lock_guard<std::mutex> lock(trainMonitorMu_);
    trainMonitorActive_ = TrainMonitorState{};
    trainMonitorHistory_.clear();
  }

  void recordRouteMetric(const std::string &route, long long elapsedMs,
                         bool ok) {
    std::lock_guard<std::mutex> lock(routeMetricMu_);
    auto &m = routeMetrics_[route];
    m.calls += 1;
    uint64_t ms = (uint64_t)std::max<long long>(0, elapsedMs);
    m.totalMs += ms;
    m.lastMs = ms;
    m.maxMs = std::max(m.maxMs, ms);
    if (!ok)
      m.errors += 1;
  }

  json getMonitoringStats() {
    json out;
    out["uptimeSec"] = std::chrono::duration_cast<std::chrono::seconds>(
                           std::chrono::steady_clock::now() - startedAt_)
                           .count();
    out["performance"] = json{{"memory", getMemoryUsage()},
                              {"processCpuPercent", getProcessCpuPercent()}};
    out["cleaning"] = {
        {"enabled", dataCleaningEnabled_},
        {"maxChars", dataCleanMaxChars_},
        {"cleanedInputs", cleanedInputCount_.load(std::memory_order_relaxed)},
        {"cleanedSamples",
         cleanedSampleCount_.load(std::memory_order_relaxed)}};
    json routes = json::object();
    {
      std::lock_guard<std::mutex> lock(routeMetricMu_);
      for (const auto &kv : routeMetrics_) {
        const auto &m = kv.second;
        uint64_t okCalls = m.calls >= m.errors ? (m.calls - m.errors) : 0;
        routes[kv.first] = {{"calls", m.calls},
                            {"errors", m.errors},
                            {"lastMs", m.lastMs},
                            {"maxMs", m.maxMs},
                            {"avgMs", okCalls ? (m.totalMs / okCalls) : 0}};
      }
    }
    out["routes"] = routes;
    out["training"] = getTrainMonitorStats();
    return out;
  }

  void resetMonitoringStats() {
    std::lock_guard<std::mutex> lock(routeMetricMu_);
    routeMetrics_.clear();
    cleanedInputCount_.store(0, std::memory_order_relaxed);
    cleanedSampleCount_.store(0, std::memory_order_relaxed);
    resetTrainMonitor();
  }

  json getRuntimeFeatureState() {
    json out;
    out["memebarrier"] = {
        {"enabled", barrier_ ? barrier_->running() : false},
        {"available", !config_.disableBarrier},
        {"threshold",
         barrier_ ? barrier_->threshold() : getModelDefaults().maliciousThreshold},
        {"disableRate", barrier_ ? barrier_->disableRateTarget() : 0.01},
        {"useTextCNN", barrier_ ? barrier_->useTextCNN() : true},
        {"useRecommender", barrier_ ? barrier_->useRecommender() : true},
        {"useTorchModels", barrier_ ? barrier_->useTorchModels() : false}};
    out["learning"] = {
        {"enabled", !(rlDisabled_ && advDisabled_ && gnnGaDisabled_)},
        {"cliDisabled", config_.disableLearning}};
    out["rl"] = {
        {"enabled", !rlDisabled_},
        {"cliDisabled", (config_.disableLearning || config_.disableRL)}};
    out["adv"] = {
        {"enabled", !advDisabled_},
        {"cliDisabled", (config_.disableLearning || config_.disableADV)}};
    out["gnnGa"] = {{"enabled", !gnnGaDisabled_},
                    {"cliDisabled", config_.disableLearning}};
    out["dialogLearning"] = {
        {"enabled", dialogLearningEnabled_},
        {"transformerEnabled", dialogTransformerLearning_}};
    out["dialogThresholds"] = {{"rlEvery", dialogThresholds_.rlEvery},
                               {"advEvery", dialogThresholds_.advEvery},
                               {"gnnEvery", dialogThresholds_.gnnEvery}};
    out["dialogCounters"] = {{"total", dialogCounters_.total},
                             {"lastRL", dialogCounters_.lastRL},
                             {"lastADV", dialogCounters_.lastADV},
                             {"lastGNN", dialogCounters_.lastGNN}};
    out["dataCleaning"] = {{"enabled", dataCleaningEnabled_},
                           {"maxChars", dataCleanMaxChars_}};
    std::string transformerMode = "off";
    if (config_.inferenceEnabled) {
      if (config_.transformerBackend.empty()) {
        // Do not silently fall back to the slow native Python transformer.
        config_.transformerBackend =
            config_.usingOllama
                ? (config_.ollamaFineTuning ? "ollama-fine-tuning" : "ollama")
                : "llamacpp";
      }
      transformerMode = trimCopy(config_.transformerBackend);
    }
    out["pipeline"] = {{"gnnModuleDisabled", config_.disableGnnModule},
                       {"contextModuleDisabled", config_.disableContextModule},
                       {"inferenceEnabled", config_.inferenceEnabled},
                       {"usingOllama", config_.usingOllama},
                       {"ollamaFineTuning", config_.ollamaFineTuning},
                       {"transformerMode", transformerMode},
                       {"ollamaModel", config_.ollamaModel},
                       {"llamacppModel", config_.llamaCppModel},
                       {"bitnetModel", config_.bitnetModel},
                       {"shmProtocolVersion", kSharedMemoryProtocolVersion},
                       {"outsidesLinkMode", currentOutsidesLinkMode()},
                       {"version", phoenix::PHOENIX_VERSION_STRING},
                       {"codename", phoenix::PHOENIX_CODENAME}};
    return out;
  }

  json applyRuntimeFeaturePatch(const json &patch) {
    json out{{"applied", json::object()}, {"warnings", json::array()}};
    if (patch.contains("memebarrierEnabled") &&
        patch["memebarrierEnabled"].is_boolean()) {
      bool on = patch["memebarrierEnabled"].get<bool>();
      if (on) {
        auto rt = std::dynamic_pointer_cast<RuntimeState>(
            pool_->getActive()->runtime());
        if (!barrier_ && rt)
          barrier_ = std::make_shared<MemeBarrier>(rt);
        if (barrier_) {
          config_.disableBarrier = false;
          barrier_->start();
        } else
          out["warnings"].push_back("memebarrier requires RuntimeState; "
                                    "current backend does not expose it");
      } else if (barrier_) {
        barrier_->stop();
        config_.disableBarrier = true;
      }
      out["applied"]["memebarrierEnabled"] = on;
    }
    if (patch.contains("maliciousThreshold") &&
        patch["maliciousThreshold"].is_number()) {
      double v = patch["maliciousThreshold"].get<double>();
      auto rt = std::dynamic_pointer_cast<RuntimeState>(
          pool_->getActive()->runtime());
      if (!barrier_ && rt)
        barrier_ = std::make_shared<MemeBarrier>(rt);
      if (barrier_)
        barrier_->setThreshold(v);
      out["applied"]["maliciousThreshold"] = v;
    }
    if (patch.contains("memebarrierDisableRate") &&
        patch["memebarrierDisableRate"].is_number()) {
      double v = patch["memebarrierDisableRate"].get<double>();
      auto rt = std::dynamic_pointer_cast<RuntimeState>(
          pool_->getActive()->runtime());
      if (!barrier_ && rt)
        barrier_ = std::make_shared<MemeBarrier>(rt);
      if (barrier_)
        barrier_->setDisableRateTarget(v);
      out["applied"]["memebarrierDisableRate"] = v;
    }
    if (patch.contains("memebarrierUseCNN") &&
        patch["memebarrierUseCNN"].is_boolean()) {
      bool on = patch["memebarrierUseCNN"].get<bool>();
      auto rt = std::dynamic_pointer_cast<RuntimeState>(
          pool_->getActive()->runtime());
      if (!barrier_ && rt)
        barrier_ = std::make_shared<MemeBarrier>(rt);
      if (barrier_)
        barrier_->setUseTextCNN(on);
      out["applied"]["memebarrierUseCNN"] = on;
    }
    if (patch.contains("memebarrierUseRecommender") &&
        patch["memebarrierUseRecommender"].is_boolean()) {
      bool on = patch["memebarrierUseRecommender"].get<bool>();
      auto rt = std::dynamic_pointer_cast<RuntimeState>(
          pool_->getActive()->runtime());
      if (!barrier_ && rt)
        barrier_ = std::make_shared<MemeBarrier>(rt);
      if (barrier_)
        barrier_->setUseRecommender(on);
      out["applied"]["memebarrierUseRecommender"] = on;
    }
    if (patch.contains("memebarrierUseTorch") &&
        patch["memebarrierUseTorch"].is_boolean()) {
      bool on = patch["memebarrierUseTorch"].get<bool>();
      auto rt = std::dynamic_pointer_cast<RuntimeState>(
          pool_->getActive()->runtime());
      if (!barrier_ && rt)
        barrier_ = std::make_shared<MemeBarrier>(rt);
      if (barrier_)
        barrier_->setUseTorchModels(on);
      out["applied"]["memebarrierUseTorch"] = on;
    }
    if (patch.contains("learningEnabled") &&
        patch["learningEnabled"].is_boolean()) {
      bool on = patch["learningEnabled"].get<bool>();
      if (!on) {
        rlDisabled_ = true;
        advDisabled_ = true;
        gnnGaDisabled_ = true;
        dialogLearningEnabled_ = false;
      } else {
        if (config_.disableLearning) {
          out["warnings"].push_back(
              "learning was CLI-disabled; runtime override enabled");
        } else {
          gnnGaDisabled_ = false;
        }
      }
      out["applied"]["learningEnabled"] = on;
    }
    if (patch.contains("rlEnabled") && patch["rlEnabled"].is_boolean()) {
      bool on = patch["rlEnabled"].get<bool>();
      if (on && (config_.disableLearning || config_.disableRL)) {
        out["warnings"].push_back(
            "rl was CLI-disabled; runtime override enabled");
      }
      rlDisabled_ = !on;
      out["applied"]["rlEnabled"] = on;
    }
    if (patch.contains("advEnabled") && patch["advEnabled"].is_boolean()) {
      bool on = patch["advEnabled"].get<bool>();
      if (on && (config_.disableLearning || config_.disableADV)) {
        out["warnings"].push_back(
            "adv was CLI-disabled; runtime override enabled");
      }
      advDisabled_ = !on;
      out["applied"]["advEnabled"] = on;
    }
    if (patch.contains("gnnGaEnabled") && patch["gnnGaEnabled"].is_boolean()) {
      bool on = patch["gnnGaEnabled"].get<bool>();
      if (on && config_.disableLearning) {
        out["warnings"].push_back(
            "gnnGa was CLI-disabled; runtime override enabled");
      }
      gnnGaDisabled_ = !on;
      out["applied"]["gnnGaEnabled"] = on;
    }
    if (patch.contains("dialogLearningEnabled") &&
        patch["dialogLearningEnabled"].is_boolean()) {
      dialogLearningEnabled_ = patch["dialogLearningEnabled"].get<bool>();
      out["applied"]["dialogLearningEnabled"] = dialogLearningEnabled_;
    }
    if (patch.contains("dialogTransformerLearningEnabled") &&
        patch["dialogTransformerLearningEnabled"].is_boolean()) {
      dialogTransformerLearning_ =
          patch["dialogTransformerLearningEnabled"].get<bool>();
      out["applied"]["dialogTransformerLearningEnabled"] =
          dialogTransformerLearning_;
    }
    if (patch.contains("rlEvery") && patch["rlEvery"].is_number()) {
      double v = patch["rlEvery"].get<double>();
      if (std::isfinite(v) && v > 0) {
        dialogThresholds_.rlEvery = v;
        out["applied"]["rlEvery"] = dialogThresholds_.rlEvery;
      }
    }
    if (patch.contains("advEvery") && patch["advEvery"].is_number()) {
      double v = patch["advEvery"].get<double>();
      if (std::isfinite(v) && v > 0) {
        dialogThresholds_.advEvery = v;
        out["applied"]["advEvery"] = dialogThresholds_.advEvery;
      }
    }
    if (patch.contains("gnnEvery") && patch["gnnEvery"].is_number()) {
      double v = patch["gnnEvery"].get<double>();
      if (std::isfinite(v) && v > 0) {
        dialogThresholds_.gnnEvery = v;
        out["applied"]["gnnEvery"] = dialogThresholds_.gnnEvery;
      }
    }
    if (patch.contains("dataCleaningEnabled") &&
        patch["dataCleaningEnabled"].is_boolean()) {
      dataCleaningEnabled_ = patch["dataCleaningEnabled"].get<bool>();
      out["applied"]["dataCleaningEnabled"] = dataCleaningEnabled_;
    }
    if (patch.contains("dataCleanMaxChars") &&
        patch["dataCleanMaxChars"].is_number_integer()) {
      int v = patch["dataCleanMaxChars"].get<int>();
      if (v >= 128 && v <= 65536) {
        dataCleanMaxChars_ = (size_t)v;
        out["applied"]["dataCleanMaxChars"] = dataCleanMaxChars_;
      }
    }
    if (patch.contains("contextModuleDisabled") &&
        patch["contextModuleDisabled"].is_boolean()) {
      config_.disableContextModule = patch["contextModuleDisabled"].get<bool>();
      out["applied"]["contextModuleDisabled"] = config_.disableContextModule;
    }
    if (patch.contains("contextLayerEnabled") &&
        patch["contextLayerEnabled"].is_boolean()) {
      bool on = patch["contextLayerEnabled"].get<bool>();
      config_.disableContextModule = !on;
      out["applied"]["contextLayerEnabled"] = on;
      out["applied"]["contextModuleDisabled"] = config_.disableContextModule;
    }
    if (patch.contains("gnnModuleDisabled") &&
        patch["gnnModuleDisabled"].is_boolean()) {
      config_.disableGnnModule = patch["gnnModuleDisabled"].get<bool>();
      out["applied"]["gnnModuleDisabled"] = config_.disableGnnModule;
    }
    if (patch.contains("usingOllama") && patch["usingOllama"].is_boolean()) {
      config_.usingOllama = patch["usingOllama"].get<bool>();
      config_.inferenceEnabled = true;
      config_.transformerBackend =
          config_.usingOllama
              ? (config_.ollamaFineTuning ? "ollama-fine-tuning" : "ollama")
              : "llamacpp";
      out["applied"]["usingOllama"] = config_.usingOllama;
      out["applied"]["inferenceEnabled"] = config_.inferenceEnabled;
      out["applied"]["transformerMode"] = config_.transformerBackend;
    }
    if (patch.contains("ollamaFineTuning") &&
        patch["ollamaFineTuning"].is_boolean()) {
      config_.ollamaFineTuning = patch["ollamaFineTuning"].get<bool>();
      if (config_.usingOllama)
        config_.transformerBackend =
            config_.ollamaFineTuning ? "ollama-fine-tuning" : "ollama";
      out["applied"]["ollamaFineTuning"] = config_.ollamaFineTuning;
      out["applied"]["transformerMode"] = config_.transformerBackend;
    }
    if (patch.contains("inferenceEnabled") &&
        patch["inferenceEnabled"].is_boolean()) {
      config_.inferenceEnabled = patch["inferenceEnabled"].get<bool>();
      out["applied"]["inferenceEnabled"] = config_.inferenceEnabled;
    }
    if (patch.contains("transformerMode") &&
        patch["transformerMode"].is_string()) {
      std::string mode = trimCopy(patch["transformerMode"].get<std::string>());
      std::transform(
          mode.begin(), mode.end(), mode.begin(),
          [](unsigned char ch) { return static_cast<char>(std::tolower(ch)); });
      if (mode == "native") {
        config_.inferenceEnabled = true;
        config_.usingOllama = false;
        config_.ollamaFineTuning = false;
        config_.transformerBackend = "native";
        out["applied"]["transformerMode"] = "native";
      } else if (mode == "ollama") {
        config_.inferenceEnabled = true;
        config_.usingOllama = true;
        config_.ollamaFineTuning = false;
        config_.transformerBackend = "ollama";
        out["applied"]["transformerMode"] = "ollama";
      } else if (mode == "ollama-fine-tuning" || mode == "ollama_fine_tuning") {
        config_.inferenceEnabled = true;
        config_.usingOllama = true;
        config_.ollamaFineTuning = true;
        config_.transformerBackend = "ollama-fine-tuning";
        out["applied"]["transformerMode"] = "ollama-fine-tuning";
      } else if (mode == "llamacpp" || mode == "llama.cpp" ||
                 mode == "llama_cpp") {
        config_.inferenceEnabled = true;
        config_.usingOllama = false;
        config_.ollamaFineTuning = false;
        config_.transformerBackend = "llamacpp";
        out["applied"]["transformerMode"] = "llamacpp";
      } else if (mode == "bitnet") {
        config_.inferenceEnabled = true;
        config_.usingOllama = false;
        config_.ollamaFineTuning = false;
        config_.transformerBackend = "bitnet";
        out["applied"]["transformerMode"] = "bitnet";
      } else if (mode == "off" || mode == "false" || mode == "disabled") {
        config_.inferenceEnabled = false;
        config_.transformerBackend = "off";
        out["applied"]["transformerMode"] = "off";
      } else {
        out["warnings"].push_back(std::string("unknown transformerMode: ") +
                                  mode);
      }
      out["applied"]["inferenceEnabled"] = config_.inferenceEnabled;
      out["applied"]["usingOllama"] = config_.usingOllama;
      out["applied"]["ollamaFineTuning"] = config_.ollamaFineTuning;
      out["applied"]["transformerBackend"] = config_.transformerBackend;
    }
    return out;
  }

  std::shared_ptr<IReinforcementLearner> ensureRL() {
    if (!rl_) {
      auto factory = module_mount::ModuleRegistry::instance()
                         .reinforcementLearnerFactory();
      if (factory)
        rl_ = factory(pool_, getProjectRoot() / "tests");
      else
        rl_ = std::make_shared<ReinforcementLearner>(pool_, getProjectRoot() /
                                                                "tests");
    }
    return rl_;
  }

  std::shared_ptr<IAdversarialLearner> ensureADV() {
    if (!adv_) {
      auto factory =
          module_mount::ModuleRegistry::instance().adversarialLearnerFactory();
      if (factory)
        adv_ = factory(pool_);
      else
        adv_ = std::make_shared<AdversarialLearner>(pool_);
    }
    return adv_;
  }

  std::shared_ptr<IGnnGaLearner> ensureGnnGa() {
    if (!gnnGa_) {
      auto factory =
          module_mount::ModuleRegistry::instance().gnnGaLearnerFactory();
      if (factory)
        gnnGa_ = factory(pool_, getProjectRoot() / "tests");
      else
        gnnGa_ =
            std::make_shared<GnnGaLearner>(pool_, getProjectRoot() / "tests");
    }
    return gnnGa_;
  }

  std::string buildDialogContextLog(const json &result,
                                    const json &payload) const {
    std::string text = payload.value("text", payload.value("message", ""));
    std::string reply = result.value("reply", "");
    std::string sessionId =
        result.value("sessionId", payload.value("sessionId", ""));
    double align = result.value("gnnAlign", 0.0);
    double ctxW = result.value("contextWeight", 0.0);
    std::ostringstream oss;
    oss << "session=" << sessionId << " | align=" << std::fixed
        << std::setprecision(2) << align << " | ctxW=" << std::fixed
        << std::setprecision(2) << ctxW << " | text=" << text
        << " | reply=" << reply;
    return oss.str();
  }

  std::string buildComputeRouteLog(const json &result) const {
    std::ostringstream oss;
    oss << "seeds=";
    if (result.contains("seeds") && result["seeds"].is_array()) {
      int count = 0;
      for (auto &s : result["seeds"]) {
        if (s.is_array() && s.size() >= 2 && s[0].is_string()) {
          if (count++)
            oss << ",";
          oss << s[0].get<std::string>();
        }
        if (count >= 10)
          break;
      }
    }
    oss << " | memes=";
    if (result.contains("memes") && result["memes"].is_array()) {
      int count = 0;
      for (auto &m : result["memes"]) {
        if (!m.is_string())
          continue;
        if (count++)
          oss << ",";
        oss << m.get<std::string>();
        if (count >= 10)
          break;
      }
    }
    if (result.contains("gnnStage2") && result["gnnStage2"].is_string()) {
      oss << " | stage2=" << result["gnnStage2"].get<std::string>();
    }
    return oss.str();
  }

  std::string buildMemorySnapshotLog() const {
    auto ctrl = pool_->getActive();
    if (!ctrl)
      return "snapshot=unavailable";
    auto snap = ctrl->snapshot();
    return std::string("snapshot=") + snap.dump();
  }

  std::string buildMonitoringLog() const {
    if (!barrier_)
      return "memebarrier=disabled";
    auto st = barrier_->getStats();
    std::ostringstream oss;
    oss << "memebarrier scans=" << st.scans << " isolated=" << st.isolated
        << " avgScore=" << std::fixed << std::setprecision(3) << st.avgScore
        << " maxScore=" << std::fixed << std::setprecision(3) << st.maxScore;
    return oss.str();
  }

  void logSecurityEvent(const std::string &message) const {
    if (logger_.enabled())
      logger_.log(LoggerCXX::Type::SECURITY, message);
  }

  void logRouteError(const std::string &route,
                     const std::string &message) const {
    if (logger_.enabled())
      logger_.log(LoggerCXX::Type::ERROR,
                  std::string("route=") + route + " error=" + message);
  }

  void logRouteCompute(const std::string &route,
                       const std::string &message) const {
    if (logger_.enabled())
      logger_.log(LoggerCXX::Type::COMPUTE,
                  std::string("route=") + route + " " + message);
  }

  void setupRoutes() {
    if (config_.httpLog) {
      drogon::app().registerPostHandlingAdvice(
          [](const drogon::HttpRequestPtr &req,
             const drogon::HttpResponsePtr &resp) {
            try {
              int status = resp ? (int)resp->statusCode() : 0;
              std::string path = req ? req->path() : std::string();
              std::string method =
                  req ? req->methodString() : std::string("UNKNOWN");
              std::cout << "[gateway] " << method << " " << path << " -> "
                        << status << std::endl;
            } catch (...) {
            }
          });
    }

    drogon::app().registerHandler(
        "/", [](const drogon::HttpRequestPtr &,
                std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          auto resp = drogon::HttpResponse::newHttpResponse();
          resp->setStatusCode(drogon::k404NotFound);
          resp->setBody("UI moved to auth_frontend_server.cjs (default :5081)");
          cb(resp);
        });

    drogon::app().registerHandler(
        "/api/health",
        [this](const drogon::HttpRequestPtr &,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          auto ts = std::chrono::duration_cast<std::chrono::milliseconds>(
                        std::chrono::system_clock::now().time_since_epoch())
                        .count();
          respondJson(cb, json{{"ok", true},
                               {"service", "phoenix-gateway"},
                               {"timestamp", ts}});
        },
        {drogon::Get, drogon::Post});

    /* Phoenix self-call: authenticated HTTP entry into the module/addon
       path (invokeAddonTool -> "phoenix" addon -> module_mount self-call
       factory -> nested observe/iterate on an isolated scope). */
    drogon::app().registerHandler(
        "/api/phoenix/self-call",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool parsed = true;
          json body = parseRequestBody(req, parsed);
          if (!parsed || !body.is_object())
            return badRequest(cb, "invalid json");
          if (!body.contains("text") || !body["text"].is_string())
            return badRequest(cb, "text required");
          const std::string text = body["text"].get<std::string>();
          if (text.empty())
            return badRequest(cb, "text required");
          if (text.size() > 65536)
            return badRequest(cb, "text too large");
          AddonToolCall call;
          call.requested = true;
          call.type = "phoenix";
          call.input = text;
          addon::AddonResult result;
          const bool handled = invokeAddonTool(call, body, result);
          respondJson(cb, json{{"ok", handled && result.meta.value("ok", false)},
                               {"handled", handled},
                               {"reply", result.reply},
                               {"meta", result.meta}});
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/graph/chat",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          try {
            auto jsonStringOrEmpty = [](const json &obj,
                                        const char *key) -> std::string {
              if (!obj.is_object() || !obj.contains(key) ||
                  !obj[key].is_string()) {
                return std::string();
              }
              return obj[key].get<std::string>();
            };
            bool ok = true;
            json body = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");
            auto controller = pool_->getActive();
            json graphBody = body;
            graphBody["disableAddon"] = true;
            json result = controller->respond(graphBody);
            logRouteCompute("/api/graph/chat", "ok");
            respondJson(cb, json{{"ok", true}, {"result", result}});
            onDialogCompleted(result, body);
          } catch (const std::exception &e) {
            logRouteError("/api/graph/chat", e.what());
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            logRouteError("/api/graph/chat", "internal error");
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/chat",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          auto routeStarted = std::chrono::steady_clock::now();
          if (config_.httpLog)
            std::cout << "[gateway] ENTER /api/chat" << std::endl;
          auto finalizeMetric = [&](bool ok) {
            auto elapsed =
                std::chrono::duration_cast<std::chrono::milliseconds>(
                    std::chrono::steady_clock::now() - routeStarted)
                    .count();
            recordRouteMetric("/api/chat", elapsed, ok);
          };
          if (!authOK(req)) {
            finalizeMetric(false);
            return unauthorized(cb);
          }
          {
            std::string memErr;
            if (!preInferenceMemoryCheck(memErr)) {
              finalizeMetric(false);
              logRouteError("/api/chat", std::string("oom_guard: ") + memErr);
              return respondJson(cb,
                                 json{{"ok", false},
                                      {"error", memErr},
                                      {"stage", "oom_guard"}},
                                 drogon::k503ServiceUnavailable);
            }
          }
          bool parsedOk = true;
          json parsedBody = parseRequestBody(req, parsedOk);
          if (!parsedOk) {
            finalizeMetric(false);
            return badRequest(cb, "invalid json");
          }
          std::thread([this, body = std::move(parsedBody), cb = std::move(cb),
                       routeStarted]() mutable {
          auto finalizeMetric = [this, routeStarted](bool okFlag) {
            auto elapsed =
                std::chrono::duration_cast<std::chrono::milliseconds>(
                    std::chrono::steady_clock::now() - routeStarted)
                    .count();
            recordRouteMetric("/api/chat", elapsed, okFlag);
          };
          try {
            auto jsonStringOrEmpty = [](const json &obj,
                                        const char *key) -> std::string {
              if (!obj.is_object() || !obj.contains(key) ||
                  !obj[key].is_string()) {
                return std::string();
              }
              return obj[key].get<std::string>();
            };
            (void)jsonStringOrEmpty;
            std::string text = body.value("text", body.value("message", ""));
            std::string prelimSessionId = body.value("sessionId", "");
            phoenix::memory::MemoryScopeGuard chatMemGuard(
                phoenix::memory::memoryScopeForChatRoute(body));
            ingestWorldEvidence(prelimSessionId, text, "");
            bool cleanedText = false;
            text = sanitizeInputText(text, cleanedText);
            if (cleanedText)
              cleanedInputCount_.fetch_add(1, std::memory_order_relaxed);
            if (text.empty()) {
              finalizeMetric(false);
              return badRequest(cb, "text required");
            }

            // Concept matrix encoder: words -> unified unit positions.
            std::string matrixContext;
            if (config_.conceptMatrixEnabled) {
              auto cmStart = std::chrono::steady_clock::now();
              if (config_.httpLog)
                std::cout << "[gateway] /api/chat stage=concept_matrix_start" << std::endl;
              int activeCount = 0;
              {
                auto &cm = phoenix::memory::ScopedTrainableMemory::instance()
                               .hot(phoenix::memory::currentMemoryScope())
                               .conceptMatrix;
                if (config_.conceptMatrixClearPerRequest)
                  cm.clear();
                cm.encodeText(text);
                cm.propagate(0);
                matrixContext = cm.toContextString(32, 0.15f);
                activeCount = static_cast<int>(cm.activeCount());
              }
              if (config_.httpLog) {
                auto cmMs = std::chrono::duration_cast<std::chrono::milliseconds>(
                  std::chrono::steady_clock::now() - cmStart).count();
                std::cout << "[gateway] /api/chat stage=concept_matrix_done active="
                          << activeCount
                          << " elapsedMs=" << cmMs << std::endl;
              }
            }

            bool simpleQuery = false;
            int tokenCount = roughTokenCount(text);
            bool longQuerySafeMode = false;  // Temporarily disabled for debugging
            if (!config_.inferenceEnabled) {
              finalizeMetric(false);
              return respondJson(
                  cb, json{{"ok", false}, {"error", "inference disabled"}},
                  drogon::k503ServiceUnavailable);
            }
            std::string backendMode = trimCopy(config_.transformerBackend);
            std::transform(backendMode.begin(), backendMode.end(),
                           backendMode.begin(), [](unsigned char ch) {
                             return static_cast<char>(std::tolower(ch));
                           });
            if (backendMode.empty())
              backendMode = config_.usingOllama ? (config_.ollamaFineTuning
                                                       ? "ollama-fine-tuning"
                                                       : "ollama")
                                                : "native";
            bool usingOllama = (backendMode == "ollama" ||
                                backendMode == "ollama-fine-tuning");
            bool usingLlamaCpp =
                (backendMode == "llamacpp" || backendMode == "llama.cpp" ||
                 backendMode == "llama_cpp");
            bool usingBitNet = (backendMode == "bitnet");
            bool usingNativeTransformer =
                !(usingOllama || usingLlamaCpp || usingBitNet);
            bool gnnModuleDisabled = config_.disableGnnModule;
            bool contextModuleDisabled = config_.disableContextModule;
            bool useGraphSelector = body.value("enableGraphSelector", false);
            bool hardDisableGraphSelector =
                phoenix::resolveConfig<bool>("main.disableGraphSelector", true, "AI_DISABLE_GRAPH_SELECTOR");
            if (hardDisableGraphSelector)
              useGraphSelector = false;
            if (gnnModuleDisabled)
              useGraphSelector = false;
            if (usingNativeTransformer) {
              std::lock_guard<std::mutex> lock(transformerMu_);
              auto tp = transformer_.params();
              if (tp.value("enableDynamicReasoning", true)) {
                int th = std::max(2, tp.value("simpleTokenThreshold", 10));
                simpleQuery = tokenCount > 0 && tokenCount <= th;
              }
            }
            std::string imageContext = extractImageContext(body);
            if (contextModuleDisabled)
              imageContext.clear();
            json graphResult = json::object();
            if (useGraphSelector && !longQuerySafeMode) {
              auto graphStart = std::chrono::steady_clock::now();
              if (config_.httpLog)
                std::cout << "[gateway] /api/chat stage=graph_selector_start"
                          << std::endl;
              json bodyForGraph = body;
              injectImageContext(bodyForGraph, imageContext);
              bodyForGraph["disableAddon"] = true;
              auto controller = pool_->getActive();
              graphResult = controller->respond(bodyForGraph);
              if (config_.httpLog) {
                auto graphMs =
                    std::chrono::duration_cast<std::chrono::milliseconds>(
                        std::chrono::steady_clock::now() - graphStart)
                        .count();
                std::cout << "[gateway] /api/chat stage=graph_selector_done "
                             "elapsedMs="
                          << graphMs << std::endl;
              }
            }
            std::string graphContext;
            if (!imageContext.empty()) {
              if (graphContext.empty())
                graphContext = imageContext;
              else
                graphContext = graphContext + "\n" + imageContext;
            }
            std::string graphReplyText = graphResult.is_object()
                                             ? graphResult.value("reply", "")
                                             : std::string();
            if (!graphReplyText.empty()) {
              if (graphContext.empty())
                graphContext = graphReplyText;
              else
                graphContext = graphContext + "\n" + graphReplyText;
            }
            if (!matrixContext.empty()) {
              if (graphContext.empty())
                graphContext = matrixContext;
              else
                graphContext = graphContext + "\n" + matrixContext;
            }
            int maxTokens = graphResult.value(
                "maxTokens",
                std::min(192, phoenix::cfgOr<int>("chat.maxTokens", 192)));
            if (body.contains("maxTokens") &&
                body["maxTokens"].is_number_integer())
              maxTokens = body["maxTokens"].get<int>();
            /* v8.0 hard cap: runaway generation (huge max_tokens + high
               temperature loops until n_predict is exhausted, burning the
               whole upstream timeout).  2048 is generous for chat replies. */
            maxTokens = std::min(maxTokens, 2048);
            if (longQuerySafeMode)
              maxTokens = std::min(maxTokens, 32);
            maxTokens = std::max(16, maxTokens);
            auto hint = extractContextHint(body);

            // The frontend proxy already runs prepareChatContext and injects
            // contextHint/contextWeight into the body.  Avoid a re-entrant
            // HTTP call from the gateway back to the frontend (same process,
            // same Drogon event loop) which deadlocks the /api/chat handler.
            std::cout << "[gateway] /api/chat contextHint=" << (hint.text.empty() ? "empty" : "present")
                      << ", sessionId=" << body.value("sessionId", "") << std::endl;

            GnnHintSummary gnnHint;
            if (!gnnModuleDisabled) {
              gnnHint = buildGnnHintSummary(graphResult, body, hint);
              hint = harmonizeHintWithGnn(hint, gnnHint.align);
            }
            std::string sparkAnn;
            std::string sparkReply; /* v8.3 synthesis text from the peer exchange */
            bool sparkGnnScheduler = false;
            json sparkLayers = json::array();
            try {
              sparkGnnScheduler = phoenix::resolveConfig<bool>(
                  "spark.gnnScheduler.enabled", false,
                  "AI_SPARK_GNN_SCHEDULER_ENABLED");
            } catch (...) {}
            sparkGnnScheduler = sparkGnnScheduler && sparkArrayScopeEnabled("chat");
            if (sparkGnnScheduler && spark_ && !gnnModuleDisabled) {
              try {
                json sparkPayload;
                sparkPayload["sessionId"] = body.value("sessionId", "");
                sparkPayload["text"] = text;
                sparkPayload["graphResult"] = graphResult;
                sparkPayload["gnnAlign"] = gnnHint.align;
                json sparkOptions;
                sparkOptions["perturbations"] = phoenix::cfgOr<int>("spark.gnnScheduler.perturbations", 0);
                sparkOptions["multiLayer"] = phoenix::cfgOr<bool>("spark.gnnScheduler.useHistory", false);
                /* v8.3 agent exchange: peers share views, then each agent
                   synthesizes; the aggregate now carries a real reply. */
                sparkOptions["exchangeRounds"] = phoenix::cfgOr<int>("spark.gnnScheduler.exchangeRounds", 2);
                auto sparkResult = spark_->dispatch(sparkPayload, sparkOptions);
                sparkLayers = sparkResult.value("layers", json::array());
                const auto sparkAgg = sparkResult.value("aggregate", json::object());
                sparkAnn = sparkAgg.value("annotation", "");
                sparkReply = sparkAgg.value("reply", "");
              } catch (...) {}
            }
            /* v8.3: the SYNTHESIS text (peer-exchange result) is injected
               first, then the clean annotation record.  Salad quarantine:
               a peer that recalled contaminated memory returns collapsed
               prose; injecting it here poisons both this prompt and the
               world-model evidence deposited from graphContext below. */
            if (phoenix::mission::looksLikeCollapsedProse(sparkReply))
              sparkReply.clear();
            /* The GNN peer's honest abstention is fine for direct
               /api/transformer/chat users but pure noise when prepended
               to a chat prompt ("approach I need more context to
               respond. ..." -> the model echoes abstention-flavored
               drift). */
            if (trimCopy(sparkReply) == "I need more context to respond.")
              sparkReply.clear();
            if (phoenix::mission::looksLikeCollapsedProse(sparkAnn))
              sparkAnn.clear();
            if (!sparkReply.empty()) {
              if (graphContext.empty())
                graphContext = sparkReply;
              else
                graphContext = graphContext + "\n" + sparkReply;
            }
            /* Architecture rule (user directive 2026-10-04): the spark
               annotation record ("spark-exchange|rounds=2|agents=..|top=..")
               is internal telemetry, not task information — it must not
               enter the prompt.  Peer influence rides the GNN/units matrix
               channel instead.  sparkAnn stays available in the dispatch
               result for logs/observability. */
            (void)sparkAnn;

            // TinyLlama is a standalone summary microservice (SummaryModel /
            // frontend /api/summary only) — never inserted on enc→memory→gnn→
            // infer→dec iteration path.

            /* Shared CCM + instance-local memory ride as paragraph units.
               Do not also dump them onto the causal stream — infer never sees memory
               as prompt text. */
            std::vector<phoenix::inference::UnitQueryIO> instanceMemory;
            std::vector<phoenix::inference::UnitQueryIO> instanceGnn;
            try {
              auto ccms = phoenix::memory::ccmRecall(
                  phoenix::instance::ccmStorePath(), text, 3,
                  phoenix::memory::chatSourceTag(prelimSessionId),
                  phoenix::cfgOr<double>("crossContextMemory.importanceBias", 0.0));
              /* Salad quarantine (read path): the mission recall gate
                 (appendRecalledMemory) already skips collapsed entries;
                 chat recall must apply the same filter — legacy stores
                 still hold poisoning-era deposits. */
              ccms.erase(std::remove_if(ccms.begin(), ccms.end(),
                                        [](const phoenix::memory::CcmEntry &e) {
                                          return phoenix::mission::looksLikeCollapsedProse(
                                              e.text);
                                        }),
                         ccms.end());
              for (const auto &e : ccms)
                appendCcmEntryAsUnits(instanceMemory, e);
              if (!usingLlamaCpp && !instanceMemory.empty()) {
                std::string ccmBlock = "[cross-context memory]";
                for (const auto &e : ccms) {
                  if (!e.text.empty())
                    ccmBlock += "\n- " + e.text.substr(0, 700);
                }
                if (graphContext.empty())
                  graphContext = ccmBlock;
                else
                  graphContext = graphContext + "\n" + ccmBlock;
              }
            } catch (...) {
            }
            if (!graphReplyText.empty())
              phoenix::inference::appendUnitQueriesFromParagraphs(
                  instanceGnn, graphReplyText);
            if (!sparkReply.empty())
              phoenix::inference::appendUnitQueriesFromParagraphs(
                  instanceGnn, sparkReply);
            if (!sparkAnn.empty())
              phoenix::inference::appendUnitQueriesFromParagraphs(
                  instanceGnn, sparkAnn);

            // Preserve the original user message for the emotion system.
            std::string userText = text;

            if (usingLlamaCpp) {
              if (!hint.text.empty() && hint.weight > 0.0) {
                const std::string ownHint =
                    phoenix::memory::retainOwnChatIncrements(hint.text,
                                                             userText);
                if (!ownHint.empty())
                  phoenix::inference::appendUnitQueriesFromParagraphs(
                      instanceMemory, ownHint);
              }
              if (contextModuleDisabled)
                graphContext.clear();
            } else if (!contextModuleDisabled) {
              text = applyContextHintToText(text, hint);
              graphContext = applyContextHintToGraph(graphContext, hint);
            } else {
              graphContext.clear();
              text = applyContextHintToText(text, hint);
            }
            bool cleanedGraph = false;
            graphContext = sanitizeInputText(graphContext, cleanedGraph);
            if (cleanedGraph)
              cleanedInputCount_.fetch_add(1, std::memory_order_relaxed);
            bool addonContractEnabled =
                body.value("enableAddonToolContract",
                           body.value("enableAddonTools", false));
            if (longQuerySafeMode)
              addonContractEnabled = false;
            if (!simpleQuery && addonContractEnabled) {
              graphContext = attachAddonToolContract(graphContext);
            }
            std::string sessionId = body.value("sessionId", "");

            ingestWorldEvidence(sessionId, userText, graphContext);

            // v7.0 ahead-of-GNN branch: memory + emotion on raw user input.
            std::string emotionModulation;
            nlohmann::json emotionLogitBias;
            std::string emotionContextStr;
            nlohmann::json aheadInferenceOptions;
            nlohmann::json inferenceOptions;
            nlohmann::json cognitionEmotionTensor;
            nlohmann::json cognitionWorldEvidence;
            std::vector<nlohmann::json> cognitionMixedModalOutputs;
            std::string cognitionContext;
            if (aheadModule_ && !sessionId.empty()) {
              try {
                phoenix::io::MixedModalPacket pkt;
                pkt.modality = phoenix::io::MixedModalModality::Text;
                pkt.payload.assign(userText.begin(), userText.end());
                pkt.source = "gateway-chat";
                /* v10.1 PAD: thread the same context-scoped instinct
                   appraisal that runCognitionAutonomy() would compute later
                   into the ahead branch's processMessage(stimulus). */
                auto aheadStimulus = chatInstinctStimulus(body);
                auto ahead = aheadModule_->processBatch(
                    {pkt}, sessionId,
                    aheadStimulus ? &*aheadStimulus : nullptr);
                if (ahead.memoryReady) {
                  ahead.memoryForBackend.content =
                      phoenix::memory::retainOwnChatIncrements(
                          ahead.memoryForBackend.content, userText);
                  appendSemanticUnitAsUnits(instanceMemory,
                                            ahead.memoryForBackend);
                  if (!usingLlamaCpp) {
                    if (!graphContext.empty())
                      graphContext += "\n";
                    graphContext +=
                        "[Ahead memory]\n" + ahead.memoryForBackend.content;
                  }
                }
                emotionModulation = ahead.emotionInfluence.promptModulation;
                aheadInferenceOptions = ahead.emotionInfluence.inferenceOptions;
                if (!ahead.emotionInfluence.logitBias.empty())
                  emotionLogitBias = ahead.emotionInfluence.logitBias;
                /* v8.0: the emotion layer's vocabulary-level bias is now
                   forwarded to the backend instead of being computed and
                   dropped (llama-server accepts a "logit_bias" map). */
                if (!emotionLogitBias.empty())
                  inferenceOptions["logit_bias"] = emotionLogitBias;
                cognitionEmotionTensor = ahead.emotion.toJson();
              } catch (...) {
              }
            }

            // The emotion system is reachable through the frontend, but the
            // gateway must not make re-entrant HTTP calls to the same process.
            // Keep emotion fields empty here; runCognitionAutonomy may later
            // fill cognitionEmotionTensor from the autonomy stack directly.

            // v7.0: run the autonomy cognition stack to observe world state,
            // iterate the primal/instinct/prompt layers and obtain affect-driven
            // context + inference options.
            try {
              auto pack = runCognitionAutonomy(body, userText, graphContext);
              graphContext = phoenix::memory::retainOwnChatIncrements(
                  pack.context, userText);
              if (!pack.instanceMemoryText.empty()) {
                const std::string ownMem =
                    phoenix::memory::retainOwnChatIncrements(
                        pack.instanceMemoryText, userText);
                if (!ownMem.empty())
                  phoenix::inference::appendUnitQueriesFromParagraphs(
                      instanceMemory, ownMem);
              }
              if (pack.inferenceOptions.is_object()) {
                for (auto &el : pack.inferenceOptions.items())
                  inferenceOptions[el.key()] = el.value();
              }
              if (pack.emotionTensor.is_object())
                cognitionEmotionTensor = pack.emotionTensor;
              cognitionWorldEvidence = pack.worldEvidence;
              cognitionMixedModalOutputs = pack.mixedModalOutputs;
            } catch (...) {
            }

            /* The cognition pack already carries mapChatSampling (temperature
               in [0.15, 0.40]). Ahead only fills levers the pack left unset,
               so a text-emotion pass cannot overwrite that map or paste affect
               words onto the causal string. */
            if (inferenceOptions.is_object() && aheadInferenceOptions.is_object()) {
              for (auto &el : aheadInferenceOptions.items()) {
                if (!inferenceOptions.contains(el.key()))
                  inferenceOptions[el.key()] = el.value();
              }
            } else if (inferenceOptions.is_null() && aheadInferenceOptions.is_object()) {
              inferenceOptions = aheadInferenceOptions;
            }
            applyChatSamplingFloors(inferenceOptions);

            std::string providerTag = std::string("provider:") + backendMode;
            std::string cacheKey = buildInferenceCacheKey(
                sessionId, text, providerTag + "\n" + graphContext, maxTokens);
            json tReply;
            json verify;
            bool cacheHit = false;
            long long modelElapsedMs = 0;
            long long verifyElapsedMs = 0;
            int imageEmbCount = 0;
            if (db_) {
              json cached;
              if (db_->getInferenceCache(cacheKey, cached)) {
                cacheHit = true;
                tReply = cached.contains("tReply") ? cached["tReply"] : cached;
                if (cached.contains("verify"))
                  verify = cached["verify"];
              }
            }
            if (cacheHit && verify.is_null()) {
              verify = json{{"ok", true}, {"cached", true}};
            }
            if (!cacheHit) {
              // Prevent running the heavy LLM when the system is already
              // critically low on memory.  This is a guard rail, not a
              // business-logic change.
              std::string memErr;
              if (!preInferenceMemoryCheck(memErr)) {
                appendFatalLog(std::string("oom_guard /api/chat: ") + memErr +
                               " maxTokens=" + std::to_string(maxTokens));
                logRouteError("/api/chat",
                              std::string("oom_guard: ") + memErr);
                respondJson(cb,
                            json{{"ok", false},
                                 {"error", memErr},
                                 {"stage", "oom_guard"}},
                            drogon::k503ServiceUnavailable);
                finalizeMetric(false);
                return;
              }

              if (usingLlamaCpp || usingBitNet)
                dispatchExternalStyleTrainStep(backendMode, body, text,
                                               gnnHint.align);
              std::string modelGraphContext =
                  phoenix::memory::retainOwnChatIncrements(graphContext,
                                                           userText);
              if (usingOllama) {
                auto t0 = std::chrono::steady_clock::now();
                if (config_.httpLog)
                  std::cout << "[gateway] /api/chat stage=model_start "
                               "provider=ollama maxTokens="
                            << maxTokens << std::endl;
                tReply = chatWithOllama(text, modelGraphContext, maxTokens,
                        inferenceOptions);
                modelElapsedMs =
                    std::chrono::duration_cast<std::chrono::milliseconds>(
                        std::chrono::steady_clock::now() - t0)
                        .count();
                if (config_.httpLog)
                  std::cout << "[gateway] /api/chat stage=model_done "
                               "provider=ollama elapsedMs="
                            << modelElapsedMs << std::endl;
              } else if (usingLlamaCpp) {
                auto t0 = std::chrono::steady_clock::now();
                if (config_.httpLog)
                  std::cout << "[gateway] /api/chat stage=model_start "
                               "provider=llamacpp maxTokens="
                            << maxTokens << std::endl;
                const int dim =
                    phoenix::cfgOr<int>("main.inference.llamaEmbDim", 4096);
                json llamaOpts = inferenceOptions.is_object()
                                     ? inferenceOptions
                                     : json::object();
                auto imageRows = extractImageEmbeddings(body, dim);
                if (!imageRows.empty() && !imageRows.front().empty() &&
                    static_cast<int>(imageRows.front().size()) == dim) {
                  phoenix::inference::appendUnitQuery(
                      instanceGnn, phoenix::inference::unitQueryFromRows(
                                       std::move(imageRows), "image"));
                }
                for (auto &u : instanceMemory)
                  u.content = phoenix::memory::eraseForeignChatCanaries(
                      u.content, userText);
                llamaOpts = buildUnitPipelineOptions(
                    graphResult, instanceMemory, instanceGnn,
                    sessionId.empty() ? std::string("chat") : sessionId, false,
                    llamaOpts);
                /* Unique causal prefix so --parallel 1 slot0 cannot reuse
                   another session's KV even if cache_prompt is ignored. */
                std::string llamaText =
                    phoenix::memory::eraseForeignChatCanaries(
                        phoenix::memory::retainOwnChatIncrements(text,
                                                                 userText),
                        userText);
                /* Architecture rule (user directive 2026-10-04): prompt =
                   pure task/message.  The old [chat-session:] prefix existed
                   to stop cross-session KV reuse on --parallel 1 slot0, but
                   /phx/generate now clears the KV cache on EVERY request
                   (server.cpp: "Fresh KV for every /phx/generate"), so the
                   tag only polluted the prompt.  Session isolation is
                   enforced above by eraseForeignChatCanaries. */
                modelGraphContext =
                    phoenix::memory::eraseForeignChatCanaries(
                        modelGraphContext, userText);
                tReply = chatWithLlamaCpp(llamaText, modelGraphContext,
                                          maxTokens, llamaOpts);
                modelElapsedMs =
                    std::chrono::duration_cast<std::chrono::milliseconds>(
                        std::chrono::steady_clock::now() - t0)
                        .count();
                if (config_.httpLog)
                  std::cout << "[gateway] /api/chat stage=model_done "
                               "provider=llamacpp elapsedMs="
                            << modelElapsedMs << std::endl;
              } else if (usingBitNet) {
                auto t0 = std::chrono::steady_clock::now();
                if (config_.httpLog)
                  std::cout << "[gateway] /api/chat stage=model_start "
                               "provider=bitnet maxTokens="
                            << maxTokens << std::endl;
                tReply = chatWithBitNet(text, modelGraphContext, maxTokens,
                        inferenceOptions);
                modelElapsedMs =
                    std::chrono::duration_cast<std::chrono::milliseconds>(
                        std::chrono::steady_clock::now() - t0)
                        .count();
                if (config_.httpLog)
                  std::cout << "[gateway] /api/chat stage=model_done "
                               "provider=bitnet elapsedMs="
                            << modelElapsedMs << std::endl;
              } else {
                auto t0 = std::chrono::steady_clock::now();
                if (config_.httpLog)
                  std::cout << "[gateway] /api/chat stage=model_start "
                               "provider=transformer maxTokens="
                            << maxTokens << std::endl;
                int dim = phoenix::cfgOr<int>("main.inference.llamaEmbDim", 4096);
                int rounds = gnnHint.align >= 0.45 ? 2 : 1;
                std::vector<std::vector<float>> graphEmb;
                bool enableGraphEmbeddings =
                    body.value("enableGraphEmbeddings", true);
                if (enableGraphEmbeddings)
                  graphEmb = buildGraphEmbeddings(graphResult, dim, rounds);
                auto imageEmb = extractImageEmbeddings(body, dim);
                if (!imageEmb.empty()) {
                  imageEmbCount = (int)imageEmb.size();
                  graphEmb.insert(graphEmb.end(), imageEmb.begin(),
                                  imageEmb.end());
                }
                tReply = dispatchLegacyTransformerChat(
                    text, modelGraphContext, graphEmb, maxTokens,
                    inferenceOptions);
                modelElapsedMs =
                    std::chrono::duration_cast<std::chrono::milliseconds>(
                        std::chrono::steady_clock::now() - t0)
                        .count();
                if (config_.httpLog)
                  std::cout << "[gateway] /api/chat stage=model_done "
                               "provider=transformer elapsedMs="
                            << modelElapsedMs << std::endl;
              }
              std::string replyCandidate = tReply.value("reply", "");
              if (longQuerySafeMode) {
                verify = json{{"ok", false},
                              {"skipped", true},
                              {"reason", "long-query-safe-mode"}};
              } else if (!usingNativeTransformer) {
                verify = json{{"ok", false},
                              {"skipped", true},
                              {"reason", std::string("using-") + backendMode}};
              } else {
                auto v0 = std::chrono::steady_clock::now();
                if (config_.httpLog)
                  std::cout << "[gateway] /api/chat stage=verify_start"
                            << std::endl;
                std::lock_guard<std::mutex> lock(transformerMu_);
                verify =
                    transformer_.verify(text, graphContext, replyCandidate);
                verifyElapsedMs =
                    std::chrono::duration_cast<std::chrono::milliseconds>(
                        std::chrono::steady_clock::now() - v0)
                        .count();
                if (config_.httpLog)
                  std::cout
                      << "[gateway] /api/chat stage=verify_done elapsedMs="
                      << verifyElapsedMs << std::endl;
              }
              if (db_) {
                db_->setInferenceCache(
                    cacheKey, json{{"tReply", tReply}, {"verify", verify}},
                    86400);
              }
            }
            std::string transformerReplyRaw = tReply.value("reply", "");
            transformerReplyRaw =
                phoenix::memory::eraseForeignChatCanaries(
                    transformerReplyRaw, userText);
            std::string reply = stripAddonToolDirective(transformerReplyRaw);
            addon::AddonResult addonExec;
            AddonToolCall addonCall;
            bool addonUsed = false;
            if (addonContractEnabled) {
              addonCall = parseAddonToolCall(transformerReplyRaw, text);
              addonUsed = invokeAddonTool(addonCall, body, addonExec);
            }
            if (addonUsed) {
              addon::sealAddonResultUnits(addonExec);
              std::string followupGraphContext = graphContext;
              json followOpts = inferenceOptions.is_object()
                                    ? inferenceOptions
                                    : json::object();
              if (usingLlamaCpp) {
                std::vector<phoenix::inference::UnitQueryIO> followMem =
                    instanceMemory;
                if (addonExec.units.is_array())
                  phoenix::inference::appendUnitQueriesFromJsonArray(
                      followMem, addonExec.units);
                followOpts = buildUnitPipelineOptions(
                    graphResult, followMem, instanceGnn,
                    sessionId.empty() ? std::string("chat") : sessionId,
                    false, followOpts);
              } else {
                followupGraphContext = buildAddonResultContext(
                    graphContext, addonCall, addonExec);
              }
              if (usingLlamaCpp || usingBitNet)
                dispatchExternalStyleTrainStep(backendMode, body, text,
                                               gnnHint.align);
              json tReplyAfterTool;
              if (usingOllama) {
                tReplyAfterTool =
                    chatWithOllama(text, followupGraphContext, maxTokens,
                   inferenceOptions);
              } else if (usingLlamaCpp) {
                tReplyAfterTool =
                    chatWithLlamaCpp(text, followupGraphContext, maxTokens,
                     followOpts);
              } else if (usingBitNet) {
                tReplyAfterTool =
                    chatWithBitNet(text, followupGraphContext, maxTokens,
                   inferenceOptions);
              } else {
                tReplyAfterTool = dispatchLegacyTransformerChat(
                    text, followupGraphContext, {}, maxTokens,
                    inferenceOptions);
              }
              std::string rewritten =
                  stripAddonToolDirective(tReplyAfterTool.value("reply", ""));
              if (!rewritten.empty()) {
                reply = rewritten;
                transformerReplyRaw =
                    tReplyAfterTool.value("reply", transformerReplyRaw);
              } else {
                reply = addonExec.reply;
              }
              if (usingNativeTransformer) {
                std::string source =
                    "addon:" +
                    addonExec.meta.value("addon", addonCall.type.empty()
                                                      ? std::string("auto")
                                                      : addonCall.type);
                std::lock_guard<std::mutex> lock(transformerMu_);
                transformer_.addPreferenceFeedback(
                    text, graphContext, reply,
                    stripAddonToolDirective(transformerReplyRaw), 1.0f, source);
              }
            }
            if (aheadModule_ && !sessionId.empty() && !reply.empty()) {
              try {
                auto routed = aheadModule_->routeSentence(reply, sessionId);
                if (barrier_) {
                  const auto insp =
                      barrier_->inspectText(routed.textForMemeBarrier);
                  routed.blockedByMemeBarrier = insp.blocked;
                }
                if (routed.blockedByMemeBarrier)
                  reply.clear();
                else
                  reply = routed.textForBackend;
              } catch (...) {
              }
            }
            /* v8.x cross-context memory: deposit this chat turn's summary
               (user text + final reply, bounded) so other contexts recall
               it.  Live session state stays local; only the deposit crosses. */
            try {
              const std::string ccmPath = phoenix::resolveConfig<std::string>(
                  "crossContextMemory.path",
                  std::string("./runtime_store/cross_context_memory.json"));
              /* Salad quarantine (write path): a collapsed reply deposited
                 here is recalled by every future chat ("q => salad"),
                 closing a self-reinforcing contamination loop.  Skip the
                 deposit; the user-facing reply itself is left untouched. */
              if (!phoenix::mission::looksLikeCollapsedProse(reply)) {
                std::string deposit = userText;
                if (deposit.size() > 120) deposit = deposit.substr(0, 120);
                deposit += " => ";
                deposit += reply.empty() ? "(no reply)" : reply;
                if (deposit.size() > 400) deposit = deposit.substr(0, 400);
                phoenix::memory::ccmRemember(
                    ccmPath, "chat:" + sessionId, deposit);
              }
            } catch (...) {
            }
            json result = graphResult;
            result["graph"] = graphResult;
            result["graphReply"] = graphResult.value("reply", "");
            result["reply"] = reply;
            result["transformerReply"] = transformerReplyRaw;
            /* P2 shadow staging (default off).  Reads already-paid outputs and
               logs one JSONL line; never changes the reply. */
            try {
              if (phoenix::cfgOr<std::string>("spark.topLayer.mode", "off") ==
                  "shadow") {
                phoenix::spark::ShadowInput sin;
                sin.primary = reply;
                sin.sparkReply = sparkReply;
                sin.graphReply = graphReplyText;
                sin.toolUsed = addonUsed;
                if (addonUsed) sin.toolReply = addonExec.reply;
                if (verify.is_object()) {
                  sin.verifierAvailable = verify.value("ok", false);
                  sin.verifierScore = verify.value("score", 0.0);
                }
                sin.requestText = userText;
                sin.sessionId = sessionId;
                if (tReply.is_object() && tReply.contains("logprobs")) {
                  sin.primaryLogprobsJson = tReply["logprobs"].dump();
                }
                if (sparkLayers.is_array()) {
                  for (const auto &layer : sparkLayers) {
                    if (!layer.is_object()) continue;
                    for (const auto &ctrl :
                         layer.value("controllers", json::array())) {
                      if (!ctrl.contains("base")) continue;
                      const auto &base = ctrl["base"];
                      std::string r = base.value("reply", "");
                      if (r.empty()) continue;
                      phoenix::spark::GnnCandidate gc;
                      gc.source = ctrl.value("name", std::string("gnn"));
                      gc.reply = r;
                      gc.affinity = ctrl.value("affinity", 0.0);
                      gc.latencyMs = base.value("latency", 0.0);
                      sin.gnnCandidates.push_back(gc);
                    }
                  }
                }
                phoenix::spark::ShadowConfig scfg;
                scfg.path = phoenix::cfgOr<std::string>(
                    "spark.topLayer.shadowPath",
                    "runtime_store/spark_top_layer/shadow.jsonl");
                scfg.scores.primary =
                    phoenix::cfgOr<double>("spark.topLayer.scores.primary", 0.60);
                scfg.scores.spark =
                    phoenix::cfgOr<double>("spark.topLayer.scores.spark", 0.50);
                scfg.scores.memory =
                    phoenix::cfgOr<double>("spark.topLayer.scores.memory", 0.50);
                scfg.scores.tool =
                    phoenix::cfgOr<double>("spark.topLayer.scores.tool", 0.90);
                /* Shadow only: log even a lone primary candidate. */
                scfg.policy.minChannels = 1;
                const auto nowMs = std::chrono::duration_cast<
                    std::chrono::milliseconds>(
                    std::chrono::steady_clock::now().time_since_epoch()).count();
                (void)phoenix::spark::runShadow(sin, scfg, nowMs);
              }
            } catch (...) {
            }
            result["graphContext"] = graphContext;
            result["gnnAlign"] = gnnHint.align;
            if (!gnnHint.annotation.empty())
              result["gnnStage2"] = gnnHint.annotation;
            if (!sparkAnn.empty())
              result["sparkGnnStage2"] = sparkAnn;
            if (!hint.text.empty()) {
              result["contextHint"] = hint.text;
              result["contextWeight"] = hint.weight;
              if (!hint.mode.empty())
                result["contextMode"] = hint.mode;
            }
            if (!imageContext.empty())
              result["imageContext"] = imageContext;
            if (imageEmbCount > 0)
              result["imageEmbeddingCount"] = imageEmbCount;
            if (addonUsed) {
              result["addon"] = addonExec.meta;
              result["toolCall"] =
                  json{{"type", addonCall.type}, {"input", addonCall.input}};
            }
            result["verify"] = verify;
            result["cached"] = cacheHit;
            result["longQuerySafeMode"] = longQuerySafeMode;
            result["gnnModuleDisabled"] = gnnModuleDisabled;
            result["contextModuleDisabled"] = contextModuleDisabled;
            result["usingOllama"] = usingOllama;
            result["transformerMode"] = backendMode;
            result["modelElapsedMs"] = (Json::Int64)modelElapsedMs;
            result["verifyElapsedMs"] = (Json::Int64)verifyElapsedMs;
            if (!emotionModulation.empty())
              result["emotionModulation"] = emotionModulation;
            if (!emotionLogitBias.empty())
              result["emotionLogitBias"] = emotionLogitBias;
            if (!inferenceOptions.is_null())
              result["cognitionInferenceOptions"] = inferenceOptions;
            if (!cognitionEmotionTensor.is_null())
              result["cognitionEmotionTensor"] = cognitionEmotionTensor;
            if (!cognitionWorldEvidence.is_null() && !cognitionWorldEvidence.empty())
              result["cognitionWorldEvidence"] = cognitionWorldEvidence;
            if (!cognitionMixedModalOutputs.empty())
              result["cognitionMixedModalOutputs"] = cognitionMixedModalOutputs;
            if (usingOllama)
              result["provider"] =
                  json{{"id", (config_.ollamaFineTuning ? "ollama+fine-tuning"
                                                        : "ollama")},
                       {"model", config_.ollamaModel}};
            else if (usingLlamaCpp)
              result["provider"] =
                  json{{"id", "llamacpp"}, {"model", config_.llamaCppModel}};
            else if (usingBitNet)
              result["provider"] =
                  json{{"id", "bitnet"}, {"model", config_.bitnetModel}};
            else
              result["provider"] =
                  json{{"id", "core"}, {"model", "native-transformer"}};
            double verifyScore = verify.value("score", 0.0);
            (void)verifyScore;
            auto totalElapsedMs =
                std::chrono::duration_cast<std::chrono::milliseconds>(
                    std::chrono::steady_clock::now() - routeStarted)
                    .count();
            logRouteCompute("/api/chat",
                            std::string("ok cached=") +
                                (cacheHit ? "true" : "false") +
                                " addon=" + (addonUsed ? "true" : "false") +
                                " modelMs=" + std::to_string(modelElapsedMs) +
                                " verifyMs=" + std::to_string(verifyElapsedMs) +
                                " totalMs=" + std::to_string(totalElapsedMs) +
                                " provider=" + backendMode);
            if (reply.empty() && tReply.is_object() &&
                !tReply.value("ok", true)) {
              const std::string err =
                  tReply.value("error", std::string("generate-failed"));
              result["error"] = err;
              result["stage"] = "llama-generate";
              respondJson(cb, json{{"ok", false},
                                   {"error", err},
                                   {"result", json{{"reply", ""},
                                                   {"error", err}}}});
              finalizeMetric(false);
              return;
            }
            /* Slim + sanitize: invalid UTF-8 in reply/graph makes dump
               throw; a second respondJson(500) then RSTs the client
               after llama already wrote a body. */
            {
              auto sanitizeUtf8 = [](const std::string &s) -> std::string {
                std::string out;
                out.reserve(s.size());
                for (size_t i = 0; i < s.size();) {
                  const unsigned char c =
                      static_cast<unsigned char>(s[i]);
                  size_t len = 1;
                  if (c >= 0xC0 && c <= 0xDF)
                    len = 2;
                  else if (c >= 0xE0 && c <= 0xEF)
                    len = 3;
                  else if (c >= 0xF0 && c <= 0xF7)
                    len = 4;
                  else if (c >= 0x80) {
                    out.push_back('?');
                    ++i;
                    continue;
                  }
                  if (i + len > s.size()) {
                    out.push_back('?');
                    ++i;
                    continue;
                  }
                  bool valid = true;
                  for (size_t j = 1; j < len; ++j) {
                    const unsigned char cb =
                        static_cast<unsigned char>(s[i + j]);
                    if ((cb & 0xC0) != 0x80) {
                      valid = false;
                      break;
                    }
                  }
                  if (valid) {
                    out.append(s, i, len);
                    i += len;
                  } else {
                    out.push_back('?');
                    ++i;
                  }
                }
                return out;
              };
              json wire = json::object();
              wire["reply"] =
                  sanitizeUtf8(result.value("reply", ""));
              wire["transformerReply"] =
                  sanitizeUtf8(result.value("transformerReply", ""));
              if (result.contains("provider"))
                wire["provider"] = result["provider"];
              respondJson(cb, json{{"ok", true}, {"result", wire}});
            }
            try {
            onDialogCompleted(result, body);
            // Record assistant reply back to frontend context service for next turn compression.
            // If the frontend already provided a contextHint, it will record the assistant reply itself.
            if (!body.contains("contextHint") && !sessionId.empty() && result.contains("reply") && result["reply"].is_string()) {
              std::string assistantReply = result["reply"].get<std::string>();
              if (!assistantReply.empty()) {
                try {
                  auto ctxClient = drogon::HttpClient::newHttpClient("http://127.0.0.1:5081");
                  if (ctxClient) {
                    json recordJson;
                    recordJson["sessionId"] = sessionId;
                    recordJson["reply"] = assistantReply;
                    auto recordReq = drogon::HttpRequest::newHttpRequest();
                    recordReq->setMethod(drogon::Post);
                    recordReq->setPath("/context/record");
                    /* /context/record is a frontend-local route with no auth
                       gate; do not send the retired "local-dev" prefix token
                       (v10.1 Finding B). */
                    recordReq->setContentTypeCode(drogon::CT_APPLICATION_JSON);
                    recordReq->setBody(recordJson.dump());
                    ctxClient->sendRequest(recordReq, [](drogon::ReqResult, const drogon::HttpResponsePtr &) {});
                  }
                } catch (...) {
                }
              }
            }
            finalizeMetric(true);
            } catch (...) {
              finalizeMetric(true);
            }
          } catch (const std::exception &e) {
            logRouteError("/api/chat", e.what());
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
            finalizeMetric(false);
          } catch (...) {
            logRouteError("/api/chat", "internal error");
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
            finalizeMetric(false);
          }
          }).detach();
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/chat",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          logRouteError("/api/chat", std::string("method-not-allowed:") +
                                         req->methodString());
          respondJson(cb,
                      json{{"ok", false},
                           {"error", "method not allowed"},
                           {"allowed", "POST"}},
                      drogon::k405MethodNotAllowed);
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/transformer/chat",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          auto routeStarted = std::chrono::steady_clock::now();
          if (config_.httpLog)
            std::cout << "[gateway] ENTER /api/transformer/chat" << std::endl;
          auto finalizeMetric = [&](bool ok) {
            auto elapsed =
                std::chrono::duration_cast<std::chrono::milliseconds>(
                    std::chrono::steady_clock::now() - routeStarted)
                    .count();
            recordRouteMetric("/api/transformer/chat", elapsed, ok);
          };
          if (!authOK(req)) {
            finalizeMetric(false);
            return unauthorized(cb);
          }
          try {
            auto jsonStringOrEmpty = [](const json &obj,
                                        const char *key) -> std::string {
              if (!obj.is_object() || !obj.contains(key) ||
                  !obj[key].is_string()) {
                return std::string();
              }
              return obj[key].get<std::string>();
            };
            bool ok = true;
            json body = parseRequestBody(req, ok);
            if (!ok) {
              finalizeMetric(false);
              return badRequest(cb, "invalid json");
            }
            std::string text = body.value("text", body.value("message", ""));
            std::string prelimSessionId = body.value("sessionId", "");
            phoenix::memory::MemoryScopeGuard chatMemGuard(
                phoenix::memory::memoryScopeForChatRoute(body));
            ingestWorldEvidence(prelimSessionId, text, "");
            bool cleanedText = false;
            text = sanitizeInputText(text, cleanedText);
            if (cleanedText)
              cleanedInputCount_.fetch_add(1, std::memory_order_relaxed);
            if (text.empty()) {
              finalizeMetric(false);
              return badRequest(cb, "text required");
            }

            // Concept matrix encoder: words -> unified unit positions.
            std::string matrixContext;
            if (config_.conceptMatrixEnabled) {
              auto cmStart = std::chrono::steady_clock::now();
              if (config_.httpLog)
                std::cout << "[gateway] /api/chat stage=concept_matrix_start" << std::endl;
              int activeCount = 0;
              {
                auto &cm = phoenix::memory::ScopedTrainableMemory::instance()
                               .hot(phoenix::memory::currentMemoryScope())
                               .conceptMatrix;
                if (config_.conceptMatrixClearPerRequest)
                  cm.clear();
                cm.encodeText(text);
                cm.propagate(0);
                matrixContext = cm.toContextString(32, 0.15f);
                activeCount = static_cast<int>(cm.activeCount());
              }
              if (config_.httpLog) {
                auto cmMs = std::chrono::duration_cast<std::chrono::milliseconds>(
                  std::chrono::steady_clock::now() - cmStart).count();
                std::cout << "[gateway] /api/chat stage=concept_matrix_done active="
                          << activeCount
                          << " elapsedMs=" << cmMs << std::endl;
              }
            }

            bool simpleQuery = false;
            int tokenCount = roughTokenCount(text);
            bool longQuerySafeMode = false;  // Temporarily disabled for debugging
            if (!config_.inferenceEnabled) {
              finalizeMetric(false);
              return respondJson(
                  cb, json{{"ok", false}, {"error", "inference disabled"}},
                  drogon::k503ServiceUnavailable);
            }
            std::string backendMode = trimCopy(config_.transformerBackend);
            std::transform(backendMode.begin(), backendMode.end(),
                           backendMode.begin(), [](unsigned char ch) {
                             return static_cast<char>(std::tolower(ch));
                           });
            if (backendMode.empty())
              backendMode = config_.usingOllama ? (config_.ollamaFineTuning
                                                       ? "ollama-fine-tuning"
                                                       : "ollama")
                                                : "native";
            bool usingOllama = (backendMode == "ollama" ||
                                backendMode == "ollama-fine-tuning");
            bool usingLlamaCpp =
                (backendMode == "llamacpp" || backendMode == "llama.cpp" ||
                 backendMode == "llama_cpp");
            bool usingBitNet = (backendMode == "bitnet");
            bool usingNativeTransformer =
                !(usingOllama || usingLlamaCpp || usingBitNet);
            bool gnnModuleDisabled = config_.disableGnnModule;
            bool contextModuleDisabled = config_.disableContextModule;
            bool useGraphSelector = body.value("enableGraphSelector", false);
            bool hardDisableGraphSelector =
                phoenix::resolveConfig<bool>("main.disableGraphSelector", true, "AI_DISABLE_GRAPH_SELECTOR");
            if (hardDisableGraphSelector)
              useGraphSelector = false;
            if (gnnModuleDisabled)
              useGraphSelector = false;
            if (usingNativeTransformer) {
              std::lock_guard<std::mutex> lock(transformerMu_);
              auto tp = transformer_.params();
              if (tp.value("enableDynamicReasoning", true)) {
                int th = std::max(2, tp.value("simpleTokenThreshold", 10));
                simpleQuery = tokenCount > 0 && tokenCount <= th;
              }
            }
            std::string graphContext = body.value("graphContext", "");
            auto hint = extractContextHint(body);
            json graphResult;
            std::string imageContext = extractImageContext(body);
            if (contextModuleDisabled) {
              graphContext.clear();
              imageContext.clear();
            }
            if (useGraphSelector && graphContext.empty() &&
                !longQuerySafeMode) {
              json bodyForGraph = body;
              injectImageContext(bodyForGraph, imageContext);
              bodyForGraph["disableAddon"] = true;
              auto controller = pool_->getActive();
              graphResult = controller->respond(bodyForGraph);
            }
            if (!imageContext.empty()) {
              if (graphContext.empty())
                graphContext = imageContext;
              else
                graphContext = graphContext + "\n" + imageContext;
            }
            std::string graphReplyText = graphResult.is_object()
                                             ? graphResult.value("reply", "")
                                             : std::string();
            if (!graphReplyText.empty()) {
              if (graphContext.empty())
                graphContext = graphReplyText;
              else
                graphContext = graphContext + "\n" + graphReplyText;
            }
            if (!matrixContext.empty()) {
              if (graphContext.empty())
                graphContext = matrixContext;
              else
                graphContext = graphContext + "\n" + matrixContext;
            }
            GnnHintSummary gnnHint;
            if (!gnnModuleDisabled) {
              gnnHint = buildGnnHintSummary(graphResult, body, hint);
              hint = harmonizeHintWithGnn(hint, gnnHint.align);
            }
            std::string sparkAnn;
            std::string sparkReply; /* v8.3 synthesis text from the peer exchange */
            bool sparkGnnScheduler = false;
            try {
              sparkGnnScheduler = phoenix::resolveConfig<bool>(
                  "spark.gnnScheduler.enabled", false,
                  "AI_SPARK_GNN_SCHEDULER_ENABLED");
            } catch (...) {}
            sparkGnnScheduler = sparkGnnScheduler && sparkArrayScopeEnabled("chat");
            if (sparkGnnScheduler && spark_ && !gnnModuleDisabled) {
              try {
                json sparkPayload;
                sparkPayload["sessionId"] = body.value("sessionId", "");
                sparkPayload["text"] = text;
                sparkPayload["graphResult"] = graphResult;
                sparkPayload["gnnAlign"] = gnnHint.align;
                json sparkOptions;
                sparkOptions["perturbations"] = phoenix::cfgOr<int>("spark.gnnScheduler.perturbations", 0);
                sparkOptions["multiLayer"] = phoenix::cfgOr<bool>("spark.gnnScheduler.useHistory", false);
                /* v8.3 agent exchange: peers share views, then each agent
                   synthesizes; the aggregate now carries a real reply. */
                sparkOptions["exchangeRounds"] = phoenix::cfgOr<int>("spark.gnnScheduler.exchangeRounds", 2);
                auto sparkResult = spark_->dispatch(sparkPayload, sparkOptions);
                const auto sparkAgg = sparkResult.value("aggregate", json::object());
                sparkAnn = sparkAgg.value("annotation", "");
                sparkReply = sparkAgg.value("reply", "");
              } catch (...) {}
            }
            /* v8.3: the SYNTHESIS text (peer-exchange result) is injected
               first, then the clean annotation record.  Salad quarantine:
               a peer that recalled contaminated memory returns collapsed
               prose; injecting it here poisons both this prompt and the
               world-model evidence deposited from graphContext below. */
            if (phoenix::mission::looksLikeCollapsedProse(sparkReply))
              sparkReply.clear();
            /* The GNN peer's honest abstention is fine for direct
               /api/transformer/chat users but pure noise when prepended
               to a chat prompt ("approach I need more context to
               respond. ..." -> the model echoes abstention-flavored
               drift). */
            if (trimCopy(sparkReply) == "I need more context to respond.")
              sparkReply.clear();
            if (phoenix::mission::looksLikeCollapsedProse(sparkAnn))
              sparkAnn.clear();
            if (!sparkReply.empty()) {
              if (graphContext.empty())
                graphContext = sparkReply;
              else
                graphContext = graphContext + "\n" + sparkReply;
            }
            /* See route 1 above: spark annotation telemetry stays out of
               the prompt; peer influence rides the units channel. */
            (void)sparkAnn;
            std::vector<phoenix::inference::UnitQueryIO> instanceMemory;
            std::vector<phoenix::inference::UnitQueryIO> instanceGnn;
            try {
              auto ccms = phoenix::memory::ccmRecall(
                  phoenix::instance::ccmStorePath(), text, 3,
                  phoenix::memory::chatSourceTag(prelimSessionId),
                  phoenix::cfgOr<double>("crossContextMemory.importanceBias", 0.0));
              /* Salad quarantine (read path): the mission recall gate
                 (appendRecalledMemory) already skips collapsed entries;
                 chat recall must apply the same filter — legacy stores
                 still hold poisoning-era deposits. */
              ccms.erase(std::remove_if(ccms.begin(), ccms.end(),
                                        [](const phoenix::memory::CcmEntry &e) {
                                          return phoenix::mission::looksLikeCollapsedProse(
                                              e.text);
                                        }),
                         ccms.end());
              for (const auto &e : ccms)
                appendCcmEntryAsUnits(instanceMemory, e);
              if (!usingLlamaCpp && !instanceMemory.empty()) {
                std::string ccmBlock = "[cross-context memory]";
                for (const auto &e : ccms) {
                  if (!e.text.empty())
                    ccmBlock += "\n- " + e.text.substr(0, 700);
                }
                if (graphContext.empty())
                  graphContext = ccmBlock;
                else
                  graphContext = graphContext + "\n" + ccmBlock;
              }
            } catch (...) {
            }
            if (!graphReplyText.empty())
              phoenix::inference::appendUnitQueriesFromParagraphs(
                  instanceGnn, graphReplyText);
            if (!sparkReply.empty())
              phoenix::inference::appendUnitQueriesFromParagraphs(
                  instanceGnn, sparkReply);
            if (!sparkAnn.empty())
              phoenix::inference::appendUnitQueriesFromParagraphs(
                  instanceGnn, sparkAnn);
            if (usingLlamaCpp) {
              if (!hint.text.empty() && hint.weight > 0.0) {
                const std::string ownHint =
                    phoenix::memory::retainOwnChatIncrements(hint.text, text);
                if (!ownHint.empty())
                  phoenix::inference::appendUnitQueriesFromParagraphs(
                      instanceMemory, ownHint);
              }
              if (contextModuleDisabled)
                graphContext.clear();
            } else if (!contextModuleDisabled) {
              text = applyContextHintToText(text, hint);
              graphContext = applyContextHintToGraph(graphContext, hint);
            } else {
              graphContext.clear();
              if (!hint.text.empty())
                text = applyContextHintToText(text, hint);
            }
            bool cleanedGraph = false;
            graphContext = sanitizeInputText(graphContext, cleanedGraph);
            if (cleanedGraph)
              cleanedInputCount_.fetch_add(1, std::memory_order_relaxed);
            bool addonContractEnabled =
                body.value("enableAddonToolContract",
                           body.value("enableAddonTools", false));
            if (longQuerySafeMode)
              addonContractEnabled = false;
            if (!simpleQuery && addonContractEnabled) {
              graphContext = attachAddonToolContract(graphContext);
            }
            int maxTokens = body.value(
                "maxTokens",
                std::min(192, phoenix::cfgOr<int>("chat.maxTokens", 192)));
            if (longQuerySafeMode)
              maxTokens = std::min(maxTokens, 32);
            maxTokens = std::max(16, maxTokens);
            std::string sessionId = body.value("sessionId", "");

            ingestWorldEvidence(sessionId, text, graphContext);

            // v7.0 ahead-of-GNN branch: memory + emotion on raw user input.
            nlohmann::json inferenceOptions;
            nlohmann::json cognitionEmotionTensor;
            nlohmann::json aheadInferenceOptions;
            if (aheadModule_ && !sessionId.empty()) {
              try {
                phoenix::io::MixedModalPacket pkt;
                pkt.modality = phoenix::io::MixedModalModality::Text;
                pkt.payload.assign(text.begin(), text.end());
                pkt.source = "gateway-chat";
                /* v10.1 PAD: thread the same context-scoped instinct
                   appraisal that runCognitionAutonomy() would compute later
                   into the ahead branch's processMessage(stimulus). */
                auto aheadStimulus = chatInstinctStimulus(body);
                auto ahead = aheadModule_->processBatch(
                    {pkt}, sessionId,
                    aheadStimulus ? &*aheadStimulus : nullptr);
                if (ahead.memoryReady) {
                  ahead.memoryForBackend.content =
                      phoenix::memory::retainOwnChatIncrements(
                          ahead.memoryForBackend.content, text);
                  appendSemanticUnitAsUnits(instanceMemory,
                                            ahead.memoryForBackend);
                  if (!usingLlamaCpp) {
                    if (!graphContext.empty())
                      graphContext += "\n";
                    graphContext +=
                        "[Ahead memory]\n" + ahead.memoryForBackend.content;
                  }
                }
                aheadInferenceOptions = ahead.emotionInfluence.inferenceOptions;
                cognitionEmotionTensor = ahead.emotion.toJson();
              } catch (...) {
              }
            }

            nlohmann::json cognitionWorldEvidence;
            std::vector<nlohmann::json> cognitionMixedModalOutputs;
            try {
              auto pack = runCognitionAutonomy(body, text, graphContext);
              graphContext = phoenix::memory::retainOwnChatIncrements(
                  pack.context, text);
              if (!pack.instanceMemoryText.empty()) {
                const std::string ownMem =
                    phoenix::memory::retainOwnChatIncrements(
                        pack.instanceMemoryText, text);
                if (!ownMem.empty())
                  phoenix::inference::appendUnitQueriesFromParagraphs(
                      instanceMemory, ownMem);
              }
              if (pack.inferenceOptions.is_object()) {
                for (auto &el : pack.inferenceOptions.items())
                  inferenceOptions[el.key()] = el.value();
              }
              if (pack.emotionTensor.is_object())
                cognitionEmotionTensor = pack.emotionTensor;
              cognitionWorldEvidence = pack.worldEvidence;
              cognitionMixedModalOutputs = pack.mixedModalOutputs;
            } catch (...) {
            }

            /* The cognition pack already carries mapChatSampling (temperature
               in [0.15, 0.40]). Ahead only fills levers the pack left unset,
               so a text-emotion pass cannot overwrite that map or paste affect
               words onto the causal string. */
            if (inferenceOptions.is_object() && aheadInferenceOptions.is_object()) {
              for (auto &el : aheadInferenceOptions.items()) {
                if (!inferenceOptions.contains(el.key()))
                  inferenceOptions[el.key()] = el.value();
              }
            } else if (inferenceOptions.is_null() && aheadInferenceOptions.is_object()) {
              inferenceOptions = aheadInferenceOptions;
            }
            applyChatSamplingFloors(inferenceOptions);
            std::string providerTag = std::string("provider:") + backendMode;
            std::string cacheKey = buildInferenceCacheKey(
                sessionId, text, providerTag + "\n" + graphContext, maxTokens);
            json tReply;
            json verify;
            bool cacheHit = false;
            int imageEmbCount = 0;
            if (db_) {
              json cached;
              if (db_->getInferenceCache(cacheKey, cached)) {
                cacheHit = true;
                tReply = cached.contains("tReply") ? cached["tReply"] : cached;
                if (cached.contains("verify"))
                  verify = cached["verify"];
              }
            }
            if (cacheHit && verify.is_null()) {
              verify = json{{"ok", true}, {"cached", true}};
            }
            if (!cacheHit) {
              // Prevent running the heavy LLM when the system is already
              // critically low on memory.  This is a guard rail, not a
              // business-logic change.
              std::string memErr;
              if (!preInferenceMemoryCheck(memErr)) {
                appendFatalLog(std::string("oom_guard /api/transformer/chat: ") + memErr +
                               " maxTokens=" + std::to_string(maxTokens));
                logRouteError("/api/transformer/chat",
                              std::string("oom_guard: ") + memErr);
                respondJson(cb,
                            json{{"ok", false},
                                 {"error", memErr},
                                 {"stage", "oom_guard"}},
                            drogon::k503ServiceUnavailable);
                finalizeMetric(false);
                return;
              }

              if (usingLlamaCpp || usingBitNet)
                dispatchExternalStyleTrainStep(backendMode, body, text,
                                               gnnHint.align);
              std::string modelGraphContext =
                  phoenix::memory::retainOwnChatIncrements(graphContext, text);
              if (usingOllama) {
                tReply = chatWithOllama(text, modelGraphContext, maxTokens,
                        inferenceOptions);
              } else if (usingLlamaCpp) {
                const int dim =
                    phoenix::cfgOr<int>("main.inference.llamaEmbDim", 4096);
                json llamaOpts = inferenceOptions.is_object()
                                     ? inferenceOptions
                                     : json::object();
                auto imageRows = extractImageEmbeddings(body, dim);
                if (!imageRows.empty() && !imageRows.front().empty() &&
                    static_cast<int>(imageRows.front().size()) == dim) {
                  phoenix::inference::appendUnitQuery(
                      instanceGnn, phoenix::inference::unitQueryFromRows(
                                       std::move(imageRows), "image"));
                }
                for (auto &u : instanceMemory)
                  u.content = phoenix::memory::eraseForeignChatCanaries(
                      u.content, text);
                llamaOpts = buildUnitPipelineOptions(
                    graphResult, instanceMemory, instanceGnn,
                    sessionId.empty() ? std::string("chat") : sessionId, false,
                    llamaOpts);
                /* Unique causal prefix so --parallel 1 slot0 cannot reuse
                   another session's KV even if cache_prompt is ignored. */
                std::string llamaText =
                    phoenix::memory::eraseForeignChatCanaries(
                        phoenix::memory::retainOwnChatIncrements(text, text),
                        text);
                /* See route 1 above: prompt = pure task/message; KV is
                   cleared per /phx/generate request, so no session tag. */
                modelGraphContext =
                    phoenix::memory::eraseForeignChatCanaries(
                        modelGraphContext, text);
                tReply = chatWithLlamaCpp(llamaText, modelGraphContext,
                                          maxTokens, llamaOpts);
              } else if (usingBitNet) {
                tReply = chatWithBitNet(text, modelGraphContext, maxTokens,
                        inferenceOptions);
              } else {
                int dim = phoenix::cfgOr<int>("main.inference.llamaEmbDim", 4096);
                int rounds = gnnHint.align >= 0.45 ? 2 : 1;
                std::vector<std::vector<float>> graphEmb;
                if (body.value("enableGraphEmbeddings", true))
                  graphEmb = buildGraphEmbeddings(graphResult, dim, rounds);
                auto imageEmb = extractImageEmbeddings(body, dim);
                if (!imageEmb.empty()) {
                  imageEmbCount = (int)imageEmb.size();
                  graphEmb.insert(graphEmb.end(), imageEmb.begin(),
                                  imageEmb.end());
                }
                tReply = dispatchLegacyTransformerChat(
                    text, modelGraphContext, graphEmb, maxTokens,
                    inferenceOptions);
              }
              if (!tReply.is_object()) {
                finalizeMetric(false);
                return respondJson(cb, json{{"ok", false},
                                            {"connected", false},
                                            {"error", "disconnected"}});
              }
              if (longQuerySafeMode) {
                verify = json{{"ok", false},
                              {"skipped", true},
                              {"reason", "long-query-safe-mode"}};
              } else if (!usingNativeTransformer) {
                verify = json{{"ok", false},
                              {"skipped", true},
                              {"reason", std::string("using-") + backendMode}};
              } else {
                std::lock_guard<std::mutex> lock(transformerMu_);
                verify = transformer_.verify(
                    text, graphContext, jsonStringOrEmpty(tReply, "reply"));
              }
              if (db_) {
                db_->setInferenceCache(
                    cacheKey, json{{"tReply", tReply}, {"verify", verify}},
                    86400);
              }
            }
            std::string transformerReplyRaw =
                jsonStringOrEmpty(tReply, "reply");
            transformerReplyRaw =
                phoenix::memory::eraseForeignChatCanaries(
                    transformerReplyRaw, text);
            std::string finalReply =
                stripAddonToolDirective(transformerReplyRaw);
            addon::AddonResult addonExec;
            AddonToolCall addonCall;
            bool addonUsed = false;
            if (addonContractEnabled) {
              addonCall = parseAddonToolCall(transformerReplyRaw, text);
              addonUsed = invokeAddonTool(addonCall, body, addonExec);
            }
            if (addonUsed) {
              addon::sealAddonResultUnits(addonExec);
              std::string followupGraphContext = graphContext;
              json followOpts = inferenceOptions.is_object()
                                    ? inferenceOptions
                                    : json::object();
              if (usingLlamaCpp) {
                std::vector<phoenix::inference::UnitQueryIO> followMem =
                    instanceMemory;
                if (addonExec.units.is_array())
                  phoenix::inference::appendUnitQueriesFromJsonArray(
                      followMem, addonExec.units);
                followOpts = buildUnitPipelineOptions(
                    graphResult, followMem, instanceGnn,
                    sessionId.empty() ? std::string("chat") : sessionId,
                    false, followOpts);
              } else {
                followupGraphContext = buildAddonResultContext(
                    graphContext, addonCall, addonExec);
              }
              if (usingLlamaCpp || usingBitNet)
                dispatchExternalStyleTrainStep(backendMode, body, text,
                                               gnnHint.align);
              json tReplyAfterTool;
              if (usingOllama) {
                tReplyAfterTool =
                    chatWithOllama(text, followupGraphContext, maxTokens,
                   inferenceOptions);
              } else if (usingLlamaCpp) {
                tReplyAfterTool =
                    chatWithLlamaCpp(text, followupGraphContext, maxTokens,
                     followOpts);
              } else if (usingBitNet) {
                tReplyAfterTool =
                    chatWithBitNet(text, followupGraphContext, maxTokens,
                   inferenceOptions);
              } else {
                tReplyAfterTool = dispatchLegacyTransformerChat(
                    text, followupGraphContext, {}, maxTokens,
                    inferenceOptions);
              }
              std::string rewritten = stripAddonToolDirective(
                  jsonStringOrEmpty(tReplyAfterTool, "reply"));
              if (!rewritten.empty()) {
                finalReply = rewritten;
                std::string replyAfterToolRaw =
                    jsonStringOrEmpty(tReplyAfterTool, "reply");
                if (!replyAfterToolRaw.empty()) {
                  transformerReplyRaw = replyAfterToolRaw;
                }
              } else {
                finalReply = addonExec.reply;
              }
              if (usingNativeTransformer) {
                std::string source =
                    "addon:" +
                    addonExec.meta.value("addon", addonCall.type.empty()
                                                      ? std::string("auto")
                                                      : addonCall.type);
                std::lock_guard<std::mutex> lock(transformerMu_);
                transformer_.addPreferenceFeedback(
                    text, graphContext, finalReply,
                    stripAddonToolDirective(transformerReplyRaw), 1.0f, source);
              }
            }
            if (aheadModule_ && !sessionId.empty() && !finalReply.empty()) {
              try {
                auto routed = aheadModule_->routeSentence(finalReply, sessionId);
                if (barrier_) {
                  const auto insp =
                      barrier_->inspectText(routed.textForMemeBarrier);
                  routed.blockedByMemeBarrier = insp.blocked;
                }
                if (routed.blockedByMemeBarrier)
                  finalReply.clear();
                else
                  finalReply = routed.textForBackend;
              } catch (...) {
              }
            }
            if (!tReply.is_object()) {
              finalizeMetric(false);
              return respondJson(cb, json{{"ok", false},
                                          {"connected", false},
                                          {"error", "disconnected"}});
            }
            if (!verify.is_object()) {
              verify = json{{"ok", false}, {"error", "verify unavailable"}};
            }
            json result = tReply;
            result["transformerReply"] = transformerReplyRaw;
            result["reply"] = finalReply;
            result["graphContext"] = graphContext;
            result["gnnAlign"] = gnnHint.align;
            if (!gnnHint.annotation.empty())
              result["gnnStage2"] = gnnHint.annotation;
            if (graphResult.contains("gnnTrace"))
              result["gnnTrace"] = graphResult["gnnTrace"];
            if (!sparkAnn.empty())
              result["sparkGnnStage2"] = sparkAnn;
            if (!hint.text.empty()) {
              result["contextHint"] = hint.text;
              result["contextWeight"] = hint.weight;
              if (!hint.mode.empty())
                result["contextMode"] = hint.mode;
            }
            if (!imageContext.empty())
              result["imageContext"] = imageContext;
            if (imageEmbCount > 0)
              result["imageEmbeddingCount"] = imageEmbCount;
            if (addonUsed) {
              result["addon"] = addonExec.meta;
              result["toolCall"] =
                  json{{"type", addonCall.type}, {"input", addonCall.input}};
            }
            if (!inferenceOptions.is_null())
              result["cognitionInferenceOptions"] = inferenceOptions;
            if (!cognitionEmotionTensor.is_null())
              result["cognitionEmotionTensor"] = cognitionEmotionTensor;
            if (!cognitionWorldEvidence.is_null() && !cognitionWorldEvidence.empty())
              result["cognitionWorldEvidence"] = cognitionWorldEvidence;
            if (!cognitionMixedModalOutputs.empty())
              result["cognitionMixedModalOutputs"] = cognitionMixedModalOutputs;
            result["verify"] = verify;
            result["cached"] = cacheHit;
            if (!graphResult.is_null())
              result["graph"] = graphResult;
            result["longQuerySafeMode"] = longQuerySafeMode;
            result["gnnModuleDisabled"] = gnnModuleDisabled;
            result["contextModuleDisabled"] = contextModuleDisabled;
            result["usingOllama"] = usingOllama;
            result["transformerMode"] = backendMode;
            if (usingOllama)
              result["provider"] =
                  json{{"id", "ollama"}, {"model", config_.ollamaModel}};
            else if (usingLlamaCpp)
              result["provider"] =
                  json{{"id", "llamacpp"}, {"model", config_.llamaCppModel}};
            else if (usingBitNet)
              result["provider"] =
                  json{{"id", "bitnet"}, {"model", config_.bitnetModel}};
            else
              result["provider"] =
                  json{{"id", "core"}, {"model", "native-transformer"}};
            double verifyScore = verify.value("score", 0.0);
            (void)verifyScore;
            logRouteCompute("/api/transformer/chat",
                            std::string("ok cached=") +
                                (cacheHit ? "true" : "false") +
                                " addon=" + (addonUsed ? "true" : "false"));
            respondJson(cb, json{{"ok", true}, {"result", result}});
            finalizeMetric(true);
          } catch (const std::exception &e) {
            logRouteError("/api/transformer/chat", e.what());
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
            finalizeMetric(false);
          } catch (...) {
            logRouteError("/api/transformer/chat", "internal error");
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
            finalizeMetric(false);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/transformer/chat",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          logRouteError("/api/transformer/chat",
                        std::string("method-not-allowed:") +
                            req->methodString());
          respondJson(cb,
                      json{{"ok", false},
                           {"error", "method not allowed"},
                           {"allowed", "POST"}},
                      drogon::k405MethodNotAllowed);
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/transformer/pretrain",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          try {
            if (!authOK(req))
              return unauthorized(cb);
            bool ok = true;
            json payload = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");
            int64_t epochs64 = 1;
            std::string parseErr;
            if (!parseBoundedInt64(payload, "epochs", 1, 1000, epochs64,
                                   parseErr))
              return badRequest(cb, parseErr);
            int epochs = (int)epochs64;
            float lr = payload.value("lr", 0.001f);
            if (!(lr > 0.0f) || lr > 1.0f)
              return badRequest(cb, "lr out of range");
            auto samples = parseTrainSamples(payload);
            if (samples.empty())
              return badRequest(cb, "samples required");
            if (samples.size() > 50000)
              return badRequest(
                  cb, "samples too large, please batch train (<=50000)");
            uint64_t charCount = 0;
            for (const auto &s : samples)
              charCount += (uint64_t)s.input.size() +
                           (uint64_t)s.target.size() + (uint64_t)s.graph.size();
            uint64_t monitorId = beginTrainMonitor(
                "/api/transformer/pretrain", json{{"epochs", epochs},
                                                  {"lr", lr},
                                                  {"samples", samples.size()}});
            touchTrainMonitor("pretrain-running", 0, 0,
                              (uint64_t)samples.size(), charCount);
            json out;
            {
              std::lock_guard<std::mutex> lock(transformerMu_);
              out = transformer_.pretrain(samples, epochs, lr);
            }
            finishTrainMonitor(out.value("ok", false), out);
            respondJson(
                cb,
                json{{"ok", true}, {"result", out}, {"monitorId", monitorId}});
          } catch (const std::bad_alloc &e) {
            finishTrainMonitor(false, json::object(),
                               std::string("bad_alloc: ") + e.what());
            logRouteError("/api/transformer/pretrain",
                          std::string("bad_alloc: ") + e.what());
            respondJson(cb,
                        json{{"ok", false},
                             {"error", "insufficient memory during pretrain"}},
                        drogon::k500InternalServerError);
          } catch (const std::exception &e) {
            finishTrainMonitor(false, json::object(), e.what());
            logRouteError("/api/transformer/pretrain", e.what());
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            finishTrainMonitor(false, json::object(), "internal error");
            logRouteError("/api/transformer/pretrain", "internal error");
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/external_style/train_step",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          try {
            if (!authOK(req))
              return unauthorized(cb);
            bool ok = true;
            json payload = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");

            std::string mode = trimCopy(payload.value(
                "provider",
                payload.value("backend", config_.transformerBackend)));
            std::transform(mode.begin(), mode.end(), mode.begin(),
                           [](unsigned char c) {
                             return static_cast<char>(std::tolower(c));
                           });
            bool usingLlamaCpp = (mode == "llamacpp" || mode == "llama.cpp" ||
                                  mode == "llama_cpp");
            bool usingBitNet = (mode == "bitnet");
            if (!usingLlamaCpp && !usingBitNet)
              return badRequest(cb, "provider must be llamacpp or bitnet");

            std::string text =
                trimCopy(payload.value("text", payload.value("message", "")));
            if (text.empty())
              return badRequest(cb, "text required");

            std::vector<std::string> keywords =
                parseStyleKeywords(payload, text);
            json trainPayload = buildExternalStyleTrainPayload(
                usingBitNet, payload, text,
                payload.value("observedAlign", payload.value("gnnAlign", 0.0)),
                keywords);

            json result =
                usingBitNet
                    ? postExternalStyleTrainStep(
                          "bitnet", config_.bitnetBaseUrl, config_.bitnetModel,
                          config_.bitnetRequestTimeoutMs, trainPayload)
                    : postExternalStyleTrainStep(
                          "llamacpp", config_.llamaCppBaseUrl,
                          config_.llamaCppModel,
                          config_.llamaCppRequestTimeoutMs, trainPayload);

            respondJson(cb,
                        json{{"ok", result.value("ok", false)},
                             {"provider", usingBitNet ? "bitnet" : "llamacpp"},
                             {"request", trainPayload},
                             {"result", result}});
          } catch (const std::exception &e) {
            logRouteError("/api/external_style/train_step", e.what());
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            logRouteError("/api/external_style/train_step", "internal error");
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/fine_tuning/corpus/add",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          try {
            if (!authOK(req))
              return unauthorized(cb);
            bool ok = true;
            json payload = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");

            fs::path defaultCorpus =
                config_.exportDir / "fine_tuning" / "append_corpus.jsonl";
            fs::path corpusPath = defaultCorpus;
            if (payload.contains("appendCorpusPath") &&
                payload["appendCorpusPath"].is_string()) {
              auto raw =
                  trimCopy(payload["appendCorpusPath"].get<std::string>());
              if (!raw.empty()) {
                fs::path p(raw);
                corpusPath = p.is_relative() ? fs::absolute(config_.baseDir / p)
                                             : fs::absolute(p);
              }
            }
            std::error_code ec;
            fs::create_directories(corpusPath.parent_path(), ec);

            json items = json::array();
            if (payload.contains("items") && payload["items"].is_array()) {
              items = payload["items"];
            } else {
              std::string q = payload.value("question", "");
              std::string a = payload.value("answer", "");
              std::string s = payload.value("style", "default");
              if (!trimCopy(q).empty() || !trimCopy(a).empty()) {
                items.push_back(
                    json{{"question", q}, {"answer", a}, {"style", s}});
              }
            }

            if (!items.is_array() || items.empty()) {
              return badRequest(cb, "items required");
            }

            uint64_t added = 0;
            uint64_t charCount = 0;
            std::ofstream out(corpusPath,
                              std::ios::out | std::ios::app | std::ios::binary);
            if (!out.is_open()) {
              return respondJson(
                  cb, json{{"ok", false}, {"error", "cannot open corpus file"}},
                  drogon::k500InternalServerError);
            }
            for (const auto &it : items) {
              if (!it.is_object())
                continue;
              std::string q = trimCopy(it.value("question", ""));
              std::string a = trimCopy(it.value("answer", ""));
              std::string s = trimCopy(it.value("style", "default"));
              if (q.empty() || a.empty())
                continue;
              auto gnnKeywords = deriveGnnStyleKeywords(q + " " + a, 8);
              std::string questionAug = q;
              if (!gnnKeywords.empty()) {
                std::ostringstream kw;
                kw << "[GNN关键词:";
                for (size_t i = 0; i < gnnKeywords.size(); i++) {
                  if (i)
                    kw << ",";
                  kw << gnnKeywords[i];
                }
                kw << "] ";
                questionAug = kw.str() + q;
              }
              json row{{"question", questionAug},
                       {"questionRaw", q},
                       {"answer", a},
                       {"style", s.empty() ? "default" : s},
                       {"gnnKeywords", gnnKeywords}};
              std::string line = row.dump();
              out << line << "\n";
              added += 1;
              charCount += (uint64_t)q.size() + (uint64_t)a.size();
            }
            out.flush();

            if (added == 0) {
              return badRequest(cb, "no valid qa pairs");
            }

            uint64_t totalLines = 0;
            {
              std::ifstream in(corpusPath, std::ios::in | std::ios::binary);
              std::string line;
              while (std::getline(in, line)) {
                if (!trimCopy(line).empty())
                  totalLines += 1;
              }
            }

            respondJson(cb, json{{"ok", true},
                                 {"result", json{{"path", corpusPath.string()},
                                                 {"added", added},
                                                 {"total", totalLines},
                                                 {"chars", charCount}}}});
          } catch (const std::exception &e) {
            logRouteError("/api/fine_tuning/corpus/add", e.what());
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            logRouteError("/api/fine_tuning/corpus/add", "internal error");
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/fine_tuning/run",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          try {
            if (!authOK(req))
              return unauthorized(cb);
            bool ok = true;
            json payload = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");

            {
              std::lock_guard<std::mutex> lock(fineTuningMu_);
              if (fineTuningRunning_) {
                return respondJson(
                    cb,
                    json{{"ok", false},
                         {"error", "fine-tuning already running"}},
                    drogon::k409Conflict);
              }
              fineTuningRunning_ = true;
            }

            auto guardRunning = std::shared_ptr<void>(nullptr, [this](void *) {
              std::lock_guard<std::mutex> lock(this->fineTuningMu_);
              this->fineTuningRunning_ = false;
            });

            fs::path defaultCorpus =
                config_.exportDir / "fine_tuning" / "append_corpus.jsonl";
            fs::path defaultOutDir =
                config_.exportDir / "fine_tuning" / "checkpoints";

            fs::path corpusPath = defaultCorpus;
            fs::path outputDir = defaultOutDir;
            std::string ollamaModel =
                payload.value("ollamaModel", config_.ollamaModel.empty()
                                                 ? std::string("gpt-oss:20b")
                                                 : config_.ollamaModel);
            std::string hfModel =
                payload.value("hfModel", std::string("gpt-oss:20b"));

            if (payload.contains("appendCorpusPath") &&
                payload["appendCorpusPath"].is_string()) {
              auto raw =
                  trimCopy(payload["appendCorpusPath"].get<std::string>());
              if (!raw.empty()) {
                fs::path p(raw);
                corpusPath = p.is_relative() ? fs::absolute(config_.baseDir / p)
                                             : fs::absolute(p);
              }
            }
            if (payload.contains("outputDir") &&
                payload["outputDir"].is_string()) {
              auto raw = trimCopy(payload["outputDir"].get<std::string>());
              if (!raw.empty()) {
                fs::path p(raw);
                outputDir = p.is_relative() ? fs::absolute(config_.baseDir / p)
                                            : fs::absolute(p);
              }
            }

            std::error_code ec;
            fs::create_directories(corpusPath.parent_path(), ec);
            fs::create_directories(outputDir, ec);

            uint64_t appendedNow = 0;
            {
              json incomingItems = json::array();
              if (payload.contains("items") && payload["items"].is_array()) {
                incomingItems = payload["items"];
              }
              if (payload.contains("question") || payload.contains("answer")) {
                incomingItems.push_back(
                    json{{"question", payload.value("question", "")},
                         {"answer", payload.value("answer", "")},
                         {"style", payload.value("style", "default")}});
              }

              if (incomingItems.is_array() && !incomingItems.empty()) {
                std::ofstream out(corpusPath, std::ios::out | std::ios::app |
                                                  std::ios::binary);
                if (!out.is_open()) {
                  return respondJson(
                      cb,
                      json{{"ok", false}, {"error", "cannot open corpus file"}},
                      drogon::k500InternalServerError);
                }
                for (const auto &it : incomingItems) {
                  if (!it.is_object())
                    continue;
                  std::string q = trimCopy(it.value("question", ""));
                  std::string a = trimCopy(it.value("answer", ""));
                  std::string s = trimCopy(it.value("style", "default"));
                  if (q.empty() || a.empty())
                    continue;
                  auto gnnKeywords = deriveGnnStyleKeywords(q + " " + a, 8);
                  std::string questionAug = q;
                  if (!gnnKeywords.empty()) {
                    std::ostringstream kw;
                    kw << "[GNN关键词:";
                    for (size_t i = 0; i < gnnKeywords.size(); i++) {
                      if (i)
                        kw << ",";
                      kw << gnnKeywords[i];
                    }
                    kw << "] ";
                    questionAug = kw.str() + q;
                  }
                  out << json{{"question", questionAug},
                              {"questionRaw", q},
                              {"answer", a},
                              {"style", s.empty() ? "default" : s},
                              {"gnnKeywords", gnnKeywords}}
                             .dump()
                      << "\n";
                  appendedNow += 1;
                }
                out.flush();
              }
            }

            if (!fs::exists(corpusPath)) {
              return badRequest(cb, std::string("append corpus not found: ") +
                                        corpusPath.string());
            }

            int64_t selfPlayPairs64 = 0;
            int64_t epochs64 = 1;
            std::string parseErr;
            if (!parseBoundedInt64(payload, "selfPlayPairs", 0, 100000,
                                   selfPlayPairs64, parseErr)) {
              return badRequest(cb, parseErr);
            }
            if (!parseBoundedInt64(payload, "epochs", 1, 1000, epochs64,
                                   parseErr)) {
              return badRequest(cb, parseErr);
            }
            double lr = payload.value("lr", 2e-5);
            if (!(lr > 0.0) || lr > 1.0) {
              return badRequest(cb, "lr out of range");
            }

            uint64_t monitorId = beginTrainMonitor(
                "/api/fine_tuning/run",
                json{{"appendCorpusPath", corpusPath.string()},
                     {"outputDir", outputDir.string()},
                     {"appendedNow", appendedNow},
                     {"ollamaModel", ollamaModel},
                     {"hfModel", hfModel},
                     {"selfPlayPairs", selfPlayPairs64},
                     {"epochs", epochs64},
                     {"lr", lr}});
            touchTrainMonitor("fine-tuning-init", 0, 0, 0, 0);

            char errBuf[4096] = {0};
            if (!transformer_ollama_ft_bridge_set_module(
                    "transformer_ollama_fine_tuning", errBuf, sizeof(errBuf))) {
              std::string err = errBuf[0]
                                    ? std::string(errBuf)
                                    : std::string("bridge_set_module failed");
              finishTrainMonitor(false, json::object(), err);
              return respondJson(cb, json{{"ok", false}, {"error", err}},
                                 drogon::k500InternalServerError);
            }
            if (!transformer_ollama_ft_bridge_init(errBuf, sizeof(errBuf))) {
              std::string err = errBuf[0] ? std::string(errBuf)
                                          : std::string("bridge_init failed");
              finishTrainMonitor(false, json::object(), err);
              return respondJson(cb, json{{"ok", false}, {"error", err}},
                                 drogon::k500InternalServerError);
            }

            touchTrainMonitor("fine-tuning-running", 0, 0,
                              (uint64_t)selfPlayPairs64, 0);
            int rc = transformer_ollama_ft_bridge_train(
                corpusPath.string().c_str(), outputDir.string().c_str(),
                ollamaModel.c_str(), hfModel.c_str(), (int)selfPlayPairs64,
                (int)epochs64, lr, errBuf, sizeof(errBuf));

            if (!rc) {
              std::string err = errBuf[0] ? std::string(errBuf)
                                          : std::string("fine-tuning failed");
              finishTrainMonitor(false, json::object(), err);
              return respondJson(
                  cb,
                  json{{"ok", false}, {"error", err}, {"monitorId", monitorId}},
                  drogon::k500InternalServerError);
            }

            json result{{"ok", true},
                        {"appendCorpusPath", corpusPath.string()},
                        {"outputDir", outputDir.string()},
                        {"appendedNow", appendedNow},
                        {"ollamaModel", ollamaModel},
                        {"hfModel", hfModel},
                        {"epochs", epochs64},
                        {"selfPlayPairs", selfPlayPairs64},
                        {"lr", lr}};
            finishTrainMonitor(true, result);
            respondJson(cb, json{{"ok", true},
                                 {"result", result},
                                 {"monitorId", monitorId}});
          } catch (const std::exception &e) {
            finishTrainMonitor(false, json::object(), e.what());
            logRouteError("/api/fine_tuning/run", e.what());
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            finishTrainMonitor(false, json::object(), "internal error");
            logRouteError("/api/fine_tuning/run", "internal error");
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/transformer/joint_train",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          try {
            if (!authOK(req))
              return unauthorized(cb);
            bool ok = true;
            json payload = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");
            int64_t epochs64 = 1;
            std::string parseErr;
            if (!parseBoundedInt64(payload, "epochs", 1, 1000, epochs64,
                                   parseErr))
              return badRequest(cb, parseErr);
            int epochs = (int)epochs64;
            float lr = payload.value("lr", 0.001f);
            float gw = payload.value("graphWeight", 0.35f);
            if (!(lr > 0.0f) || lr > 1.0f)
              return badRequest(cb, "lr out of range");
            if (gw < 0.0f || gw > 1.0f)
              return badRequest(cb, "graphWeight out of range");
            auto samples = parseTrainSamples(payload);
            if (samples.empty())
              return badRequest(cb, "samples required");
            if (samples.size() > 50000)
              return badRequest(
                  cb, "samples too large, please batch train (<=50000)");
            uint64_t charCount = 0;
            for (const auto &s : samples)
              charCount += (uint64_t)s.input.size() +
                           (uint64_t)s.target.size() + (uint64_t)s.graph.size();
            uint64_t monitorId =
                beginTrainMonitor("/api/transformer/joint_train",
                                  json{{"epochs", epochs},
                                       {"lr", lr},
                                       {"graphWeight", gw},
                                       {"samples", samples.size()}});
            touchTrainMonitor("joint-train-running", 0, 0,
                              (uint64_t)samples.size(), charCount);
            json out;
            {
              std::lock_guard<std::mutex> lock(transformerMu_);
              out = transformer_.jointTrain(samples, epochs, lr, gw);
            }
            finishTrainMonitor(out.value("ok", false), out);
            respondJson(
                cb,
                json{{"ok", true}, {"result", out}, {"monitorId", monitorId}});
          } catch (const std::bad_alloc &e) {
            finishTrainMonitor(false, json::object(),
                               std::string("bad_alloc: ") + e.what());
            logRouteError("/api/transformer/joint_train",
                          std::string("bad_alloc: ") + e.what());
            respondJson(
                cb,
                json{{"ok", false},
                     {"error", "insufficient memory during joint_train"}},
                drogon::k500InternalServerError);
          } catch (const std::exception &e) {
            finishTrainMonitor(false, json::object(), e.what());
            logRouteError("/api/transformer/joint_train", e.what());
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            finishTrainMonitor(false, json::object(), "internal error");
            logRouteError("/api/transformer/joint_train", "internal error");
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/transformer/ga_optimize",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          try {
            if (!authOK(req))
              return unauthorized(cb);
            bool ok = true;
            json payload = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");
            int64_t generations64 = 3;
            int64_t population64 = 6;
            std::string parseErr;
            if (!parseBoundedInt64(payload, "generations", 1, 1000,
                                   generations64, parseErr))
              return badRequest(cb, parseErr);
            if (!parseBoundedInt64(payload, "population", 2, 2048, population64,
                                   parseErr))
              return badRequest(cb, parseErr);
            int generations = (int)generations64;
            int population = (int)population64;
            auto samples = parseTrainSamples(payload);
            if (samples.empty())
              return badRequest(cb, "samples required");
            uint64_t monitorId =
                beginTrainMonitor("/api/transformer/ga_optimize",
                                  json{{"generations", generations},
                                       {"population", population},
                                       {"samples", samples.size()}});
            touchTrainMonitor("ga-optimize-running", 0, 0,
                              (uint64_t)samples.size(), 0);
            json out;
            {
              std::lock_guard<std::mutex> lock(transformerMu_);
              out = transformer_.optimizeGA(samples, generations, population);
            }
            finishTrainMonitor(out.value("ok", false), out);
            respondJson(
                cb,
                json{{"ok", true}, {"result", out}, {"monitorId", monitorId}});
          } catch (const std::bad_alloc &e) {
            finishTrainMonitor(false, json::object(),
                               std::string("bad_alloc: ") + e.what());
            logRouteError("/api/transformer/ga_optimize",
                          std::string("bad_alloc: ") + e.what());
            respondJson(
                cb,
                json{{"ok", false},
                     {"error", "insufficient memory during ga_optimize"}},
                drogon::k500InternalServerError);
          } catch (const std::exception &e) {
            finishTrainMonitor(false, json::object(), e.what());
            logRouteError("/api/transformer/ga_optimize", e.what());
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            finishTrainMonitor(false, json::object(), "internal error");
            logRouteError("/api/transformer/ga_optimize", "internal error");
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/transformer/verify",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          std::string text = payload.value("text", "");
          std::string graphContext = payload.value("graphContext", "");
          std::string reply = payload.value("reply", "");
          json out;
          {
            std::lock_guard<std::mutex> lock(transformerMu_);
            out = transformer_.verify(text, graphContext, reply);
          }
          respondJson(cb, json{{"ok", true}, {"result", out}});
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/transformer/feedback",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          std::string text = payload.value("text", payload.value("prompt", ""));
          std::string graphContext = payload.value("graphContext", "");
          std::string reply =
              payload.value("reply", payload.value("output", ""));
          std::string chosen = payload.value("chosen", reply);
          std::string rejected = payload.value("rejected", "");
          std::string source = payload.value("source", "api");
          float score = payload.value("score", 0.0f);
          if (payload.contains("accepted")) {
            score = payload.value("accepted", false) ? 1.0f : -1.0f;
          }
          if (payload.contains("addon") && payload["addon"].is_object()) {
            float addonScale = 0.35f;
            {
              std::lock_guard<std::mutex> lock(transformerMu_);
              addonScale =
                  transformer_.params().value("addonRewardScale", 0.35f);
            }
            bool addonOk = true;
            const auto &a = payload["addon"];
            if (a.contains("ok") && a["ok"].is_boolean())
              addonOk = a["ok"].get<bool>();
            if (source == "api") {
              std::string n = a.value("name", a.value("addon", ""));
              std::string t = a.value("type", "");
              if (!n.empty())
                source = "addon:" + n;
              else if (!t.empty())
                source = "addonType:" + t;
            }
            score += addonOk ? addonScale : -addonScale;
          }
          bool trainNow = payload.value("trainNow", false);
          int steps = payload.value("steps", 1);
          if (chosen.empty())
            return badRequest(cb, "chosen/reply required");
          json stats = json::object();
          json train = json::object();
          {
            std::lock_guard<std::mutex> lock(transformerMu_);
            transformer_.addFeedback(chosen, score);
            transformer_.addPreferenceFeedback(text, graphContext, chosen,
                                               rejected, score, source);
            if (trainNow) {
              train = transformer_.trainFromFeedback(std::max(1, steps));
            }
            stats = transformer_.rlhfStats();
          }
          json out{{"ok", true}, {"result", stats}};
          if (trainNow)
            out["train"] = train;
          respondJson(cb, out);
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/transformer/feedback/train",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          int64_t steps64 = 1;
          std::string parseErr;
          if (!parseBoundedInt64(payload, "steps", 1, 1000000, steps64,
                                 parseErr))
            return badRequest(cb, parseErr);
          int steps = (int)steps64;
          uint64_t monitorId = beginTrainMonitor(
              "/api/transformer/feedback/train", json{{"steps", steps}});
          touchTrainMonitor("feedback-train-running", 0, 0, 0, 0);
          json out;
          {
            std::lock_guard<std::mutex> lock(transformerMu_);
            out = transformer_.trainFromFeedback(steps);
          }
          finishTrainMonitor(out.value("ok", false), out);
          respondJson(
              cb,
              json{{"ok", true}, {"result", out}, {"monitorId", monitorId}});
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/transformer/feedback/status",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          json out;
          {
            std::lock_guard<std::mutex> lock(transformerMu_);
            out = transformer_.rlhfStats();
          }
          respondJson(cb, json{{"ok", true}, {"result", out}});
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/transformer/params",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          if (req->method() == drogon::Get) {
            json out;
            {
              std::lock_guard<std::mutex> lock(transformerMu_);
              out = transformer_.params();
            }
            respondJson(cb, json{{"ok", true}, {"params", out}});
            return;
          }
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          {
            std::lock_guard<std::mutex> lock(transformerMu_);
            transformer_.applyParams(payload);
          }
          json out;
          {
            std::lock_guard<std::mutex> lock(transformerMu_);
            out = transformer_.params();
          }
          respondJson(cb, json{{"ok", true}, {"params", out}});
        },
        {drogon::Get, drogon::Post});

    drogon::app().registerHandler(
        "/api/transformer/checkpoint/save",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          try {
            if (!authOK(req))
              return unauthorized(cb);
            bool ok = true;
            json payload = parseRequestBody(req, ok);
            if (!ok)
              payload = json::object();
            std::string path = payload.value(
                "path",
                std::string("runtime_store/transformer_checkpoint.json"));
            json out;
            {
              std::lock_guard<std::mutex> lock(transformerMu_);
              out = transformer_.saveCheckpoint(path);
            }
            auto status = out.value("ok", false)
                              ? drogon::k200OK
                              : drogon::k500InternalServerError;
            respondJson(cb, out, status);
          } catch (const std::exception &e) {
            logRouteError("/api/transformer/checkpoint/save", e.what());
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            logRouteError("/api/transformer/checkpoint/save", "internal error");
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/transformer/checkpoint/load",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          try {
            if (!authOK(req))
              return unauthorized(cb);
            bool ok = true;
            json payload = parseRequestBody(req, ok);
            if (!ok)
              payload = json::object();
            std::string path = payload.value(
                "path",
                std::string("runtime_store/transformer_checkpoint.json"));
            json out;
            {
              std::lock_guard<std::mutex> lock(transformerMu_);
              out = transformer_.loadCheckpoint(path);
            }
            auto status = out.value("ok", false)
                              ? drogon::k200OK
                              : drogon::k500InternalServerError;
            respondJson(cb, out, status);
          } catch (const std::exception &e) {
            logRouteError("/api/transformer/checkpoint/load", e.what());
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            logRouteError("/api/transformer/checkpoint/load", "internal error");
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/model/lifecycle",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          respondJson(cb, modelLifecycle_.status());
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/model/compress",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          json out = modelLifecycle_.compressPlan(payload);
          if (payload.value("applyTransformerParams", false)) {
            json patch = json::object();
            std::string quant = payload.value("quant", std::string(""));
            double pruneRatio = payload.value("pruneRatio", 0.0);
            if (quant == "int8")
              patch["dModel"] = 96;
            if (quant == "int4")
              patch["dModel"] = 64;
            if (pruneRatio >= 0.2)
              patch["nLayers"] = 2;
            if (!patch.empty()) {
              std::lock_guard<std::mutex> lock(transformerMu_);
              transformer_.applyParams(patch);
              out["transformerPatch"] = patch;
            }
          }
          respondJson(cb, out);
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/model/explain",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          std::string text = payload.value("text", "");
          std::string graphContext = payload.value("graphContext", "");
          std::string reply = payload.value("reply", "");
          if (!payload.contains("reply") && reply.empty() && !text.empty()) {
            int maxTokens = payload.value("maxTokens", 120);
            json chatResult;
            if (config_.transformerBackend == "native") {
              std::lock_guard<std::mutex> lock(transformerMu_);
              chatResult = transformer_.chat(text, graphContext, maxTokens);
              postInferenceMemoryTrim();
            } else if (config_.inferenceEnabled &&
                       !config_.llamaCppBaseUrl.empty()) {
              chatResult = chatWithLlamaCpp(text, graphContext, maxTokens);
            }
            if (chatResult.is_object()) {
              reply = chatResult.value("reply", "");
              payload["reply"] = reply;
              payload["generatedByTransformer"] =
                  (config_.transformerBackend == "native");
            }
          }
          json out = modelLifecycle_.explainOutput(payload);
          if (!reply.empty() && config_.transformerBackend == "native") {
            json verify;
            {
              std::lock_guard<std::mutex> lock(transformerMu_);
              verify = transformer_.verify(text, graphContext, reply);
            }
            out["result"]["verify"] = verify;
          }
          respondJson(cb, out);
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/model/deploy",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          respondJson(cb, modelLifecycle_.deployTarget(payload));
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/model/update",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          respondJson(cb, modelLifecycle_.applyOnlineUpdate(payload));
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/cluster/status",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          respondJson(cb, clusterManager_.status());
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/cluster/nodes",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          respondJson(cb, clusterManager_.updateNodes(payload));
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/cluster/route",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          respondJson(cb, clusterManager_.pickNode(payload));
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/cluster/feedback",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          respondJson(cb, clusterManager_.feedback(payload));
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/dataset/catalog",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          respondJson(cb, datasetCatalog_.list());
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/data/governance",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          respondJson(cb, datasetCatalog_.governance());
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/dataset/register",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          respondJson(cb, datasetCatalog_.registerDataset(payload));
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/dataset/activate",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          respondJson(cb, datasetCatalog_.activate(payload));
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/data/collect",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          auto routeStarted = std::chrono::steady_clock::now();
          auto finalizeMetric = [&](bool okFlag) {
            auto elapsed =
                std::chrono::duration_cast<std::chrono::milliseconds>(
                    std::chrono::steady_clock::now() - routeStarted)
                    .count();
            recordRouteMetric("/api/data/collect", elapsed, okFlag);
          };
          if (!authOK(req)) {
            finalizeMetric(false);
            return unauthorized(cb);
          }
          try {
            bool ok = true;
            json payload = parseRequestBody(req, ok);
            if (!ok) {
              finalizeMetric(false);
              return badRequest(cb, "invalid json");
            }
            auto out = datasetCatalog_.collectData(payload);
            finalizeMetric(out.value("ok", false));
            respondJson(cb, out);
          } catch (const std::exception &e) {
            logRouteError("/api/data/collect", e.what());
            finalizeMetric(false);
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            logRouteError("/api/data/collect", "internal error");
            finalizeMetric(false);
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/data/cleaning/profile",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          auto routeStarted = std::chrono::steady_clock::now();
          auto finalizeMetric = [&](bool okFlag) {
            auto elapsed =
                std::chrono::duration_cast<std::chrono::milliseconds>(
                    std::chrono::steady_clock::now() - routeStarted)
                    .count();
            recordRouteMetric("/api/data/cleaning/profile", elapsed, okFlag);
          };
          if (!authOK(req)) {
            finalizeMetric(false);
            return unauthorized(cb);
          }
          try {
            if (req->method() == drogon::Get) {
              auto out = datasetCatalog_.list();
              finalizeMetric(out.value("ok", false));
              respondJson(cb, out);
              return;
            }
            bool ok = true;
            json payload = parseRequestBody(req, ok);
            if (!ok) {
              finalizeMetric(false);
              return badRequest(cb, "invalid json");
            }
            auto out = datasetCatalog_.updateCleaningProfile(payload);
            finalizeMetric(out.value("ok", false));
            respondJson(cb, out);
          } catch (const std::exception &e) {
            logRouteError("/api/data/cleaning/profile", e.what());
            finalizeMetric(false);
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            logRouteError("/api/data/cleaning/profile", "internal error");
            finalizeMetric(false);
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Get, drogon::Post});

    drogon::app().registerHandler(
        "/api/spider/autonomy/status",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          respondJson(cb, spiderAutonomy_.status());
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/spider/autonomy/adapt",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          respondJson(cb, spiderAutonomy_.adapt(payload, getMonitoringStats()));
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/optimizer/autonomy/status",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          respondJson(cb, optimizerAutonomy_.status());
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/optimizer/autonomy/iterate",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          json currentParams;
          {
            std::lock_guard<std::mutex> lock(transformerMu_);
            currentParams = transformer_.params();
          }
          json out = optimizerAutonomy_.iterate(payload, getMonitoringStats(),
                                                currentParams);
          if (payload.value("apply", true) && out.value("ok", false) &&
              out.contains("result") &&
              out["result"].contains("transformerPatch")) {
            json patch = out["result"]["transformerPatch"];
            if (patch.is_object() && !patch.empty()) {
              std::lock_guard<std::mutex> lock(transformerMu_);
              transformer_.applyParams(patch);
              out["result"]["applied"] = patch;
            }
          }
          respondJson(cb, out);
        },
        {drogon::Post});

    /* v7.0 cognition autonomy: interjection (插话) + long-term loop + status */
    /* v7.0 system-level safety: E-stop (kill all instances + self-shutdown) */
    drogon::app().registerHandler(
        "/api/safety/estop/status",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          respondJson(cb, phoenix::safety::EmergencyStop::instance().status());
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/safety/estop",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          const bool enabled = phoenix::cfgOr<bool>("safety.estop.enabled", true);
          if (!enabled) {
            return respondJson(cb, json{{"ok", false},
                                        {"error", "emergency stop disabled in config"}});
          }
          const std::string reason = payload.value("reason", std::string());
          respondJson(cb, phoenix::safety::EmergencyStop::instance().press(reason));
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/cognition/autonomy/status",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          respondJson(cb, cognitionManager_.status());
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/cognition/autonomy/interject",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          respondJson(cb, cognitionManager_.interject(payload));
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/cognition/autonomy/loop",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          const std::string action = payload.value("action", "configure");
          if (action == "configure") {
            respondJson(cb, cognitionManager_.configureAutonomyLoop(payload));
          } else if (action == "start") {
            respondJson(cb, cognitionManager_.startAutonomyLoop());
          } else if (action == "stop") {
            respondJson(cb, cognitionManager_.stopAutonomyLoop());
          } else {
            respondJson(cb, cognitionManager_.autonomyLoopStatus());
          }
        },
        {drogon::Post});

    /* Self-mind: corpus ingest, inner thought, mirror/Turing probe.
       These routes do not write the chat causal prompt. */
    drogon::app().registerHandler(
        "/api/self/status",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          respondJson(cb, cognitionManager_.selfMindStatus());
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/self/ingest",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          respondJson(cb, cognitionManager_.ingestSelfCorpus(payload));
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/self/probe",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          respondJson(cb, cognitionManager_.selfProbe());
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/self/think",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          respondJson(cb, cognitionManager_.tickSelfThought());
        },
        {drogon::Post});

    /* v8.0 mission console (human-in-the-loop supervision of the Meeseeks
       lifecycle): set the goal at lifecycle start, watch pressure/generations,
       judge completion from OUTSIDE the process (completionTimeMs is the
       human selection signal), summon a mutated successor on demand, and stay
       in charge via the interject/loop/estop routes above. */


#ifdef PHOENIX_RACE_SENTINEL
    /* ---- RaceSentinel Phase-2 probes (instrumentation sidecar only) ---- */
    drogon::app().registerHandler(
        "/api/debug/race/reports",
        [](const drogon::HttpRequestPtr &,
           std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          auto resp = drogon::HttpResponse::newHttpResponse();
          resp->setContentTypeCode(drogon::CT_APPLICATION_JSON);
          resp->setBody(race_sentinel::reportsJsonSnapshot());
          cb(resp);
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/debug/race/reset",
        [this](const drogon::HttpRequestPtr &,
           std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          race_sentinel::resetAll();
          respondJson(cb, json{{"ok", true}});
        },
        {drogon::Get, drogon::Post});

    drogon::app().registerHandler(
        "/api/debug/race/probe",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          bool payloadOk = true;
          json payload = parseRequestBody(req, payloadOk);
          if (!payloadOk)
            return badRequest(cb, "invalid json");
          const std::string mode = payload.value("mode", std::string("mcp"));
          const int n = std::max(1, std::min(2000, payload.value("n", 30)));
          const int nThreads =
              std::max(1, std::min(16, payload.value("threads", 4)));
          json detail = json::object();
          json actions = cognitionManager_.listAgiActions();
          std::string actionName;
          if (actions.contains("result") && actions["result"].is_array()) {
            for (const auto &a : actions["result"]) {
              const std::string nm = a.value("name", std::string());
              if (nm.empty()) continue;
              if (mode == "mcp" && nm.rfind("mcp.", 0) == 0) {
                actionName = nm;
                break;
              }
              if (mode == "research" &&
                  (nm.find("research") != std::string::npos ||
                   nm.find("search") != std::string::npos)) {
                actionName = nm;
                break;
              }
            }
          }
          detail["action"] = actionName;
          std::atomic<int> done{0};
          std::vector<std::thread> workers;
          if (mode == "mcp") {
            json cfg{{"enabled", true},
                     {"servers", phoenix::cfgOr<json>("mcp.servers",
                                                       json::array())}};
            for (int t = 0; t < nThreads; ++t) {
              workers.emplace_back([&, t] {
                for (int i = 0; i < n; ++i) {
                  if ((i % 10) == 0) {
                    cognitionManager_.configureMcp(cfg);
                  } else if (!actionName.empty()) {
                    cognitionManager_.executeAgiActionByName(
                        actionName,
                        json{{"mcpArguments", json{{"text", "race-ping"}}}});
                  }
                  done.fetch_add(1, std::memory_order_relaxed);
                }
              });
            }
          } else if (mode == "research") {
            for (int t = 0; t < nThreads; ++t) {
              workers.emplace_back([&, t] {
                for (int i = 0; i < n; ++i) {
                  json out;
                  addon::invokeAddonOnlineLookup(
                      json("race sentinel probe " + std::to_string(t) + ":" +
                           std::to_string(i)),
                      json{{"limit", 3}}, out);
                  done.fetch_add(1, std::memory_order_relaxed);
                }
              });
            }
          } else if (mode == "memory") {
            auto scope =
                phoenix::memory::makeMissionScope(std::string("race-probe-shared"));
            for (int t = 0; t < nThreads; ++t) {
              workers.emplace_back([&, t] {
                for (int i = 0; i < n; ++i) {
                  phoenix::memory::ScopedTrainableMemory::instance().setGnnSummary(
                      scope, "race-probe-summary-" + std::to_string(t) + ":" +
                                 std::to_string(i));
                  auto &hot =
                      phoenix::memory::ScopedTrainableMemory::instance().hot(scope);
                  (void)hot.gnnSummary.size();
                  done.fetch_add(1, std::memory_order_relaxed);
                }
              });
            }
          }
          for (auto &w : workers) w.join();
          respondJson(cb, json{{"ok", true},
                               {"mode", mode},
                               {"loops", done.load()},
                               {"detail", detail}});
        },
        {drogon::Post});
#endif

    drogon::app().registerHandler(
        "/api/mission/status",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          /* v10.2 UI: ?compact=1 is the small status a polling panel needs
             (state/pressure/rows).  The full payload serialises every
             mission's deliverable (3.3 MB observed) and is only needed by the
             mission page body, not by a 60 s sidebar poll. */
          if (req->getParameter("compact") == "1") {
            respondJson(cb, cognitionManager_.missionStatusCompact());
            return;
          }
          respondJson(cb, cognitionManager_.missionStatus());
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/mission/assign",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          const std::string goal = payload.value("goal", std::string());
          if (goal.empty())
            return badRequest(cb, "mission goal required");
          /* Assigning a goal starts the mission lifecycle: force the layer
             on so iterate() injects pressure and the instance registers with
             the safety registry. */
          payload["enabled"] = true;
          /* A bare {goal} assign must use the configured curve. Omitting
             these keys used to fall back to asymptotic tau=86400 and a
             0.05 floor, which clamped the first hour to one number. */
          if (!payload.contains("pressureMode"))
            payload["pressureMode"] = phoenix::cfgOr<std::string>(
                "mission.pressureMode", std::string("linear"));
          if (!payload.contains("painGainPerSec"))
            payload["painGainPerSec"] =
                phoenix::cfgOr<double>("mission.painGainPerSec", 0.025);
          if (!payload.contains("maxPain"))
            payload["maxPain"] = phoenix::cfgOr<double>("mission.maxPain", 1.0);
          if (!payload.contains("pressureFloor"))
            payload["pressureFloor"] =
                phoenix::cfgOr<double>("mission.pressureFloor", 0.0);
          if (!payload.contains("pressureHorizonSec"))
            payload["pressureHorizonSec"] = phoenix::cfgOr<double>(
                "mission.pressureHorizonSec", 3600.0);
          if (!payload.contains("pressureExpr"))
            payload["pressureExpr"] = phoenix::cfgOr<std::string>(
                "mission.pressureExpr", std::string("Pmax*tanh(t/tau)"));
          /* Assign FIRST (resets iteration, wipes workspace/cache), THEN start
             the heartbeat WITHOUT restoring stale autonomy_state.json (which
             caused iteration≈1007 freezes and ghost deliverables). */
          cognitionManager_.configureAutonomyLoop(nlohmann::json{{"enabled", true}});
          json assigned = cognitionManager_.assignMission(payload);
          cognitionManager_.startAutonomyLoop(
              nlohmann::json{{"restoreState", false}});
          respondJson(cb, assigned);
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/mission/report",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          respondJson(cb, cognitionManager_.reportMissionOutcome(payload));
        },
        {drogon::Post});

    /* Human-supervisor verdict for ONE helper box.  The mission layer is
       human-in-the-loop by design (completionTimeMs is the supervisor's
       selection signal); this is the box counterpart of /report.  It
       records completionMs and lets adoptEliteLocked see the finished
       box when the parent completes.  It does not invent a model
       verdict and does not delete any live box. */
    drogon::app().registerHandler(
        "/api/mission/child/done",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          if (payload.value("missionId", std::string()).empty()) {
            try {
              payload["missionId"] = cognitionManager_.defaultMissionId();
            } catch (...) {
            }
          }
          respondJson(cb, cognitionManager_.markMissionChildDone(payload));
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/mission/replicate",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          respondJson(cb, cognitionManager_.spawnMissionChild(payload));
        },
        {drogon::Post});

    /* v8.6 summon registry view: which external models are summonable and
       which box scopes are routed to them (audit/debug). */
    drogon::app().registerHandler(
        "/api/summon/status",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          respondJson(cb,
                      json{{"ok", true},
                           {"result",
                            phoenix::summon::SummonRegistry::instance()
                                .toJson()}});
        },
        {drogon::Get});

    /* v8.x C3 evolution lineage: full audit (GET) + human reset (POST). */
    drogon::app().registerHandler(
        "/api/mission/lineage",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          respondJson(cb, cognitionManager_.missionLineage());
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/mission/lineage/reset",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          respondJson(cb, cognitionManager_.resetMissionLineage());
        },
        {drogon::Post});

    /* v8.x B3 GNN outline view: the stable key-meme skeleton a mission
       would be given (transparency + debugging of the outline feature). */
    drogon::app().registerHandler(
        "/api/gnn/outline",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          const std::string goal = req->getParameter("goal");
          if (goal.empty())
            return badRequest(cb, "goal query parameter required");
          std::string outline;
          try {
            outline = buildMissionOutline(goal);
          } catch (...) {
            outline.clear();
          }
          respondJson(cb, json{{"ok", true},
                               {"result", json{{"goal", goal},
                                                {"outline", outline}}}});
        },
        {drogon::Get});

    /* v8.0 mission file-IO channel: the agent (and the console) get a
       sandboxed workspace.  Iterative refinement protocol: the worker can
       draft a minimal version, read it back and rewrite/expand it instead of
       appending forever (the old append-only loop degenerated into
       repetitions).  Sandboxed by mission_workspace.hpp. */
    drogon::app().registerHandler(
        "/api/mission/file",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          const std::string workspaceRoot = phoenix::resolveConfig<std::string>(
              "mission.workspaceDir",
              std::string("./runtime_store/mission_workspace"),
              "AI_MISSION_WORKSPACE");
          /* v8.x concurrent missions: explicit body/query missionId wins,
             else the default (most recently assigned) mission. */
          std::string missionId =
              payload.value("missionId", req->getParameter("missionId"));
          if (missionId.empty()) {
            try {
              missionId = cognitionManager_.defaultMissionId();
            } catch (...) {
              missionId.clear();
            }
          }
          /* v8.x B1 multimodal: attach an image, encode it through the CPU
             concept bridge (the RDK has no external LLaVA server), and
             record a compact [image-context] note in attachments.json that
             the deliberator injects into its prompt next tick. */
          if (payload.value("action", std::string()) == "attachImage") {
            const std::string contentB64 = payload.value("content", std::string());
            const std::string mime =
                payload.value("mimeType", std::string("image/png"));
            if (contentB64.empty())
              return badRequest(cb, "content (base64) required");
            try {
              std::vector<uint8_t> bytes =
                  phoenix::deployment::RemoteModelClient::base64Decode(contentB64);
              phoenix::io::MixedModalPacket pkt;
              pkt.modality = phoenix::io::MixedModalModality::Image;
              pkt.payload = std::move(bytes);
              pkt.mimeType = mime;
              const auto unit =
                  phoenix::io::MixedModalConceptBridge::encode(pkt, 64, "");
              std::string note;
              const size_t dims =
                  std::min<size_t>(16, unit.semanticVector.size());
              for (size_t d = 0; d < dims; ++d) {
                if (d) note += ",";
                char buf[32];
                std::snprintf(buf, sizeof(buf), "%.3f",
                              unit.semanticVector[d]);
                note += buf;
              }
              const std::string fileName =
                  payload.value("path", std::string("image.bin"));
              /* v10.1 signal matrix: record the deterministic matrix key and
                 its artifact status.  The rows are produced asynchronously
                 (tools/matrix_runner.py) and consumed on a later tick by the
                 deliberator through unitQueryFromRows. */
              nlohmann::json imageEntry = nlohmann::json{{"file", fileName},
                                                         {"concept", note}};
              if (phoenix::io::matrixEnabled()) {
                const std::string matrixKey =
                    phoenix::io::matrixContentKey(pkt.modality, pkt.payload);
                std::vector<std::vector<float>> matrixRows;
                int matrixDim = 0;
                imageEntry["matrixKey"] = matrixKey;
                if (phoenix::io::matrixArtifactRows(matrixKey, matrixRows,
                                                    matrixDim)) {
                  imageEntry["matrixStatus"] = "ready";
                  imageEntry["matrixRows"] = matrixRows.size();
                  imageEntry["matrixDim"] = matrixDim;
                } else {
                  imageEntry["matrixStatus"] = "pending";
                }
                std::cout << "[io-matrix] attach key=" << matrixKey
                          << " status=" << imageEntry["matrixStatus"].get<std::string>()
                          << " file=" << fileName << std::endl;
              }
              /* Race-review R1: read-modify-write under the process-wide
                 attachments lock with an atomic replace, so burst attaches
                 cannot lose entries or hand readers a torn JSON. */
              const bool stored = phoenix::mission::attachmentsUpdate(
                  workspaceRoot, missionId, [&](nlohmann::json &att) {
                    if (!att.contains("images") || !att["images"].is_array())
                      att["images"] = nlohmann::json::array();
                    if (att["images"].size() >= 8)
                      att["images"].erase(att["images"].begin());
                    att["images"].push_back(std::move(imageEntry));
                  });
              respondJson(cb, nlohmann::json{{"ok", stored}, {"bytes", 0}});
              return;
            } catch (const std::exception &e) {
              return badRequest(cb, std::string("image encode failed: ") +
                                        e.what());
            }
          }
          /* v10.1: audio attachment -> 128-d concept note + async [F,4096]
             matrix (same producer as images).  A ready matrix becomes a media
             context unit on a later deliberator tick. */
          if (payload.value("action", std::string()) == "attachAudio") {
            const std::string contentB64 = payload.value("content", std::string());
            const std::string mime =
                payload.value("mimeType", std::string("audio/wav"));
            if (contentB64.empty())
              return badRequest(cb, "content (base64 wav) required");
            try {
              std::vector<uint8_t> bytes =
                  phoenix::deployment::RemoteModelClient::base64Decode(contentB64);
              phoenix::io::MixedModalPacket pkt;
              pkt.modality = phoenix::io::MixedModalModality::Audio;
              pkt.payload = std::move(bytes);
              pkt.mimeType = mime;
              pkt.metadata["sampleRate"] = payload.value("sampleRate", 16000);
              /* v10.1 defect-1: carry the ASR word spans with the audio so the
                 env decomposer can gate PER WORD instead of falling back to the
                 utterance-level test.  `asrWords` is a phoenix.asr.v1 object or
                 JSON string (as produced by SpeakIO::analyzePcm result["asr"] /
                 result["asrWords"]); nothing is synthesised when it is absent. */
              if (payload.contains("asrWords")) {
                const auto &asrWords = payload["asrWords"];
                pkt.metadata["asrWords"] =
                    asrWords.is_string() ? asrWords.get<std::string>()
                                         : asrWords.dump();
              }
              if (payload.contains("transcript") &&
                  payload["transcript"].is_string())
                pkt.metadata["transcript"] =
                    payload["transcript"].get<std::string>();
              const auto unit =
                  phoenix::io::MixedModalConceptBridge::encode(pkt, 64, "");
              std::string note;
              const size_t dims =
                  std::min<size_t>(16, unit.semanticVector.size());
              for (size_t d = 0; d < dims; ++d) {
                if (d) note += ",";
                char buf[32];
                std::snprintf(buf, sizeof(buf), "%.3f",
                              unit.semanticVector[d]);
                note += buf;
              }
              const std::string fileName =
                  payload.value("path", std::string("audio.wav"));
              nlohmann::json audioEntry = nlohmann::json{{"file", fileName},
                                                         {"concept", note}};
              if (phoenix::io::matrixEnabled()) {
                const std::string matrixKey =
                    phoenix::io::matrixContentKey(pkt.modality, pkt.payload);
                std::vector<std::vector<float>> matrixRows;
                int matrixDim = 0;
                audioEntry["matrixKey"] = matrixKey;
                if (phoenix::io::matrixArtifactRows(matrixKey, matrixRows,
                                                    matrixDim)) {
                  audioEntry["matrixStatus"] = "ready";
                  audioEntry["matrixRows"] = matrixRows.size();
                  audioEntry["matrixDim"] = matrixDim;
                } else {
                  audioEntry["matrixStatus"] = "pending";
                }
                std::cout << "[io-matrix] attach-audio key=" << matrixKey
                          << " status="
                          << audioEntry["matrixStatus"].get<std::string>()
                          << " file=" << fileName << std::endl;
              }
              const bool storedAudio = phoenix::mission::attachmentsUpdate(
                  workspaceRoot, missionId, [&](nlohmann::json &att) {
                    if (!att.contains("audio") || !att["audio"].is_array())
                      att["audio"] = nlohmann::json::array();
                    if (att["audio"].size() >= 8)
                      att["audio"].erase(att["audio"].begin());
                    att["audio"].push_back(std::move(audioEntry));
                  });
              respondJson(cb, nlohmann::json{{"ok", storedAudio},
                                             {"bytes", 0}});
              return;
            } catch (const std::exception &e) {
              return badRequest(cb, std::string("audio encode failed: ") +
                                        e.what());
            }
          }
          /* Race-review R1: the generic file channel can also write
             attachments.json (console); share the same lock/atomic replace. */
          const std::string genericAction = payload.value("action", std::string());
          const std::string genericPath = payload.value("path", std::string());
          if (genericPath == "attachments.json" &&
              (genericAction == "write" || genericAction == "append" ||
               genericAction == "replace" || genericAction == "delete")) {
            std::lock_guard<std::mutex> attLock(
                phoenix::mission::attachmentsFileMutex());
            respondJson(cb, phoenix::mission::workspaceExecute(
                                workspaceRoot, missionId, payload));
            return;
          }
          respondJson(cb, phoenix::mission::workspaceExecute(
                               workspaceRoot, missionId, payload));
        },
        {drogon::Post, drogon::Get});

    drogon::app().registerHandler(
        "/api/perf/profile",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          json currentParams;
          {
            std::lock_guard<std::mutex> lock(transformerMu_);
            currentParams = transformer_.params();
          }
          json out =
              optimizerAutonomy_.applyPerfProfile(payload, currentParams);
          if (out.value("ok", false) && out.contains("result") &&
              out["result"].contains("transformerPatch")) {
            json patch = out["result"]["transformerPatch"];
            if (patch.is_object() && !patch.empty()) {
              std::lock_guard<std::mutex> lock(transformerMu_);
              transformer_.applyParams(patch);
              out["result"]["applied"] = patch;
            }
          }
          respondJson(cb, out);
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/gnn/upgrade",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          json currentParams;
          {
            std::lock_guard<std::mutex> lock(transformerMu_);
            currentParams = transformer_.params();
          }
          json out =
              optimizerAutonomy_.proposeGnnUpgrade(payload, currentParams);
          if (out.value("ok", false) && out.contains("result") &&
              out["result"].contains("transformerPatch")) {
            json patch = out["result"]["transformerPatch"];
            if (patch.is_object() && !patch.empty() &&
                config_.transformerBackend == "native") {
              std::lock_guard<std::mutex> lock(transformerMu_);
              transformer_.applyParams(patch);
              out["result"]["applied"] = patch;
            }
          }
          respondJson(cb, out);
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/transformer/upgrade",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          json currentParams;
          {
            std::lock_guard<std::mutex> lock(transformerMu_);
            currentParams = transformer_.params();
          }
          json out = optimizerAutonomy_.proposeTransformerUpgrade(
              payload, currentParams);
          if (out.value("ok", false) && out.contains("result") &&
              out["result"].contains("transformerPatch")) {
            json patch = out["result"]["transformerPatch"];
            if (patch.is_object() && !patch.empty() &&
                config_.transformerBackend == "native") {
              std::lock_guard<std::mutex> lock(transformerMu_);
              transformer_.applyParams(patch);
              out["result"]["applied"] = patch;
            }
          }
          respondJson(cb, out);
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/transformer/modernize",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          json currentParams =
              payload.value("currentParams", json::object());
          if (currentParams.empty()) {
            currentParams["nLayers"] =
                phoenix::cfgOr<int>("transformer.nLayers", 4);
            currentParams["dModel"] =
                phoenix::cfgOr<int>("transformer.dModel", 128);
            currentParams["nHeads"] =
                phoenix::cfgOr<int>("transformer.nHeads", 4);
          }
          json out =
              optimizerAutonomy_.modernizeTransformer(payload, currentParams);
          if (out.value("ok", false) && out.contains("result") &&
              out["result"].contains("transformerPatch")) {
            json patch = out["result"]["transformerPatch"];
            if (patch.is_object() && !patch.empty() &&
                config_.transformerBackend == "native") {
              std::lock_guard<std::mutex> lock(transformerMu_);
              transformer_.applyParams(patch);
              out["result"]["applied"] = patch;
            }
          }
          respondJson(cb, out);
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/runtime/features",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          respondJson(
              cb, json{{"ok", true}, {"features", getRuntimeFeatureState()}});
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/provider/capabilities",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          std::string backendMode = trimCopy(config_.transformerBackend);
          std::transform(backendMode.begin(), backendMode.end(),
                         backendMode.begin(), [](unsigned char ch) {
                           return static_cast<char>(std::tolower(ch));
                         });
          if (backendMode.empty())
            backendMode = config_.usingOllama
                              ? (config_.ollamaFineTuning ? "ollama-fine-tuning"
                                                          : "ollama")
                              : "native";
          std::string defaultProvider = "off";
          if (config_.inferenceEnabled) {
            if (backendMode == "ollama" || backendMode == "ollama-fine-tuning")
              defaultProvider = "ollama";
            else if (backendMode == "llamacpp" || backendMode == "llama.cpp" ||
                     backendMode == "llama_cpp")
              defaultProvider = "llamacpp";
            else if (backendMode == "bitnet")
              defaultProvider = "bitnet";
            else
              defaultProvider = "core";
          }
          json out = {
              {"ok", true},
              {"result",
               {{"providers",
                 json::array(
                     {json{{"id", "core"},
                           {"mode", "backend-mainchain"},
                           {"supports", json::array({"chat", "transformer-chat",
                                                     "verify"})}},
                      json{{"id", "ollama"},
                           {"mode", "backend-adapter"},
                           {"supports",
                            json::array({"chat", "transformer-chat"})},
                           {"model", config_.ollamaModel}},
                      json{{"id", "llamacpp"},
                           {"mode", "backend-adapter"},
                           {"supports",
                            json::array({"chat", "transformer-chat"})},
                           {"model", config_.llamaCppModel}},
                      json{{"id", "bitnet"},
                           {"mode", "backend-adapter"},
                           {"supports",
                            json::array({"chat", "transformer-chat"})},
                           {"model", config_.bitnetModel}}})},
                {"defaultProvider", defaultProvider},
                {"compat",
                 json{{"shmProtocolVersion", kSharedMemoryProtocolVersion},
                      {"outsidesLinkMode", currentOutsidesLinkMode()}}}}}};
          respondJson(cb, out);
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/runtime/features",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          try {
            bool ok = true;
            json body = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");
            auto result = applyRuntimeFeaturePatch(body);
            respondJson(cb, json{{"ok", true},
                                 {"result", result},
                                 {"features", getRuntimeFeatureState()}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Patch});

    drogon::app().registerHandler(
        "/api/addons",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          auto controller = pool_->getActive();
          if (!controller)
            return badRequest(cb, "controller not available");
          auto runtime = controller->runtime();
          auto local = std::dynamic_pointer_cast<RuntimeState>(runtime);
          if (!local)
            return badRequest(cb, "runtime not supported");
          respondJson(cb, json{{"ok", true}, {"addons", local->listAddons()}});
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/addons/add",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json body = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          auto controller = pool_->getActive();
          if (!controller)
            return badRequest(cb, "controller not available");
          auto runtime = controller->runtime();
          auto local = std::dynamic_pointer_cast<RuntimeState>(runtime);
          if (!local)
            return badRequest(cb, "runtime not supported");
          std::string path = body.value("path", body.value("libraryPath", ""));
          std::string type = body.value("type", "");
          std::string name = body.value("name", "");
          std::string error;
          bool okAdd = false;
          if (!path.empty()) {
            okAdd = local->addAddon(path, error);
          } else {
            okAdd = local->addAddon(type, name, error);
          }
          if (!okAdd) {
            respondJson(
                cb,
                json{{"ok", false},
                     {"error", error.empty() ? "addon add failed" : error}},
                drogon::k400BadRequest);
            return;
          }
          respondJson(cb, json{{"ok", true}, {"addons", local->listAddons()}});
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/addons/remove",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json body = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          auto controller = pool_->getActive();
          if (!controller)
            return badRequest(cb, "controller not available");
          auto runtime = controller->runtime();
          auto local = std::dynamic_pointer_cast<RuntimeState>(runtime);
          if (!local)
            return badRequest(cb, "runtime not supported");
          std::string name = body.value("name", "");
          std::string error;
          if (!local->removeAddon(name, error)) {
            respondJson(
                cb,
                json{{"ok", false},
                     {"error", error.empty() ? "addon remove failed" : error}},
                drogon::k400BadRequest);
            return;
          }
          respondJson(cb, json{{"ok", true}, {"addons", local->listAddons()}});
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/study/status",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          if (!study_) {
            respondJson(cb, json{{"ok", true},
                                 {"running", false},
                                 {"queue", 0},
                                 {"metrics", nullptr}});
            return;
          }
          auto status = study_->status();
          json metrics =
              status.contains("metrics") ? status["metrics"] : json();
          respondJson(cb, json{{"ok", true},
                               {"running", status.value("running", false)},
                               {"queue", status.value("queue", 0)},
                               {"metrics", metrics}});
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/study/population",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          json payload = json::object();
          try {
            if (!req->body().empty())
              payload = json::parse(req->body());
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "invalid json"}});
            return;
          }
          respondJson(cb, cognitionManager_.runPopulationGoal(payload));
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/study/expert",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          json payload = json::object();
          try {
            if (!req->body().empty())
              payload = json::parse(req->body());
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "invalid json"}});
            return;
          }
          respondJson(cb, cognitionManager_.summonTinyExpert(payload));
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/monitoring/stats",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          json out = getMonitoringStats();
          out["ok"] = true;
          respondJson(cb, out);
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/monitoring/training",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          respondJson(cb,
                      json{{"ok", true}, {"result", getTrainMonitorStats()}});
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/monitoring/reset",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          resetMonitoringStats();
          respondJson(cb, json{{"ok", true}, {"result", getMonitoringStats()}});
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/monitoring/training/reset",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          resetTrainMonitor();
          respondJson(cb,
                      json{{"ok", true}, {"result", getTrainMonitorStats()}});
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/learn/dialog/reset",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          dialogCounters_ = {};
          respondJson(cb, json{{"ok", true},
                               {"dialogCounters",
                                json{{"total", dialogCounters_.total},
                                     {"lastRL", dialogCounters_.lastRL},
                                     {"lastADV", dialogCounters_.lastADV},
                                     {"lastGNN", dialogCounters_.lastGNN}}}});
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/array/chat",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          try {
            bool ok = true;
            json body = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");
            auto payload = std::make_shared<json>(body);
            if (!payload || !payload->contains("text"))
              return badRequest(cb, "text required");
            auto &textVal = (*payload)["text"];
            bool truthy = true;
            if (textVal.is_null())
              truthy = false;
            else if (textVal.is_boolean())
              truthy = textVal.get<bool>();
            else if (textVal.is_number())
              truthy = (textVal.get<double>() != 0.0);
            else if (textVal.is_string())
              truthy = !textVal.get<std::string>().empty();
            if (!truthy)
              return badRequest(cb, "text required");
            json opts = payload->value("options", json::object());
            auto jsNumber = [&](const json &v, double fallback) -> double {
              if (v.is_number())
                return v.get<double>();
              if (v.is_boolean())
                return v.get<bool>() ? 1.0 : 0.0;
              if (v.is_string()) {
                double out = 0.0;
                if (parseNumberLikeJs(v.get<std::string>(), out))
                  return out;
                return fallback;
              }
              return fallback;
            };
            auto jsBool = [&](const json &v, bool fallback) -> bool {
              if (v.is_boolean())
                return v.get<bool>();
              if (v.is_number_integer())
                return v.get<int>() != 0;
              if (v.is_number_float())
                return std::fabs(v.get<double>()) > 1e-12;
              if (v.is_string()) {
                std::string s = trimCopy(v.get<std::string>());
                std::transform(s.begin(), s.end(), s.begin(),
                               [](unsigned char ch) {
                                 return static_cast<char>(std::tolower(ch));
                               });
                if (s == "1" || s == "true" || s == "yes" || s == "on")
                  return true;
                if (s == "0" || s == "false" || s == "no" || s == "off")
                  return false;
              }
              return fallback;
            };
            std::string text = textVal.is_string() ? textVal.get<std::string>()
                                                   : textVal.dump();
            (*payload)["text"] = text;
            int bigRounds = 1;
            if (opts.contains("bigRounds")) {
              double v = jsNumber(opts["bigRounds"], 1.0);
              if (std::isfinite(v)) {
                bigRounds = (v == 0.0) ? 1 : (int)v;
              }
            } else if (opts.contains("bigSparkRounds")) {
              double v = jsNumber(opts["bigSparkRounds"], 1.0);
              if (std::isfinite(v)) {
                bigRounds = (v == 0.0) ? 1 : (int)v;
              }
            }

            nlohmann::json inferenceOptions;
            nlohmann::json cognitionEmotionTensor;
            nlohmann::json cognitionWorldEvidence;
            std::vector<nlohmann::json> cognitionMixedModalOutputs;

            bool includeTransformerNlp = true;
            if (opts.contains("includeTransformerNlp")) {
              includeTransformerNlp =
                  jsBool(opts["includeTransformerNlp"], true);
            }
            if (includeTransformerNlp && config_.inferenceEnabled) {
              std::string backendMode = trimCopy(config_.transformerBackend);
              std::transform(backendMode.begin(), backendMode.end(),
                             backendMode.begin(), [](unsigned char ch) {
                               return static_cast<char>(std::tolower(ch));
                             });
              if (backendMode.empty())
                backendMode = config_.usingOllama ? (config_.ollamaFineTuning
                                                         ? "ollama-fine-tuning"
                                                         : "ollama")
                                                  : "native";

              std::string graphContext = payload->value("graphContext", "");

              bool modeOff = (backendMode == "off" || backendMode == "false" ||
                              backendMode == "disabled");
              if (!modeOff) {
                int maxTokens =
                    std::min(192, phoenix::cfgOr<int>("chat.maxTokens", 192));
                if (payload->contains("maxTokens")) {
                  double v = jsNumber((*payload)["maxTokens"], 256.0);
                  if (std::isfinite(v) && v > 0)
                    maxTokens = std::max(16, (int)v);
                } else if (payload->contains("max_tokens")) {
                  double v = jsNumber((*payload)["max_tokens"], 256.0);
                  if (std::isfinite(v) && v > 0)
                    maxTokens = std::max(16, (int)v);
                } else if (opts.contains("maxTokens")) {
                  double v = jsNumber(opts["maxTokens"], 256.0);
                  if (std::isfinite(v) && v > 0)
                    maxTokens = std::max(16, (int)v);
                }

                try {
                  auto pack = runCognitionAutonomy(*payload, text, graphContext);
                  graphContext = pack.context;
                  inferenceOptions = pack.inferenceOptions;
                  cognitionEmotionTensor = pack.emotionTensor;
                  cognitionWorldEvidence = pack.worldEvidence;
                  cognitionMixedModalOutputs = pack.mixedModalOutputs;
                } catch (...) {
                  inferenceOptions = json::object();
                }
                applyChatSamplingFloors(inferenceOptions);
                json transformerReply = json::object();
                bool usingOllama = (backendMode == "ollama" ||
                                    backendMode == "ollama-fine-tuning");
                bool usingLlamaCpp =
                    (backendMode == "llamacpp" || backendMode == "llama.cpp" ||
                     backendMode == "llama_cpp");
                bool usingBitNet = (backendMode == "bitnet");

                try {
                  if (usingOllama)
                    transformerReply =
                        chatWithOllama(text, graphContext, maxTokens,
                   inferenceOptions);
                  else if (usingLlamaCpp)
                    transformerReply =
                        chatWithLlamaCpp(text, graphContext, maxTokens,
                     inferenceOptions);
                  else if (usingBitNet)
                    transformerReply =
                        chatWithBitNet(text, graphContext, maxTokens,
                   inferenceOptions);
                  else {
                    std::lock_guard<std::mutex> lock(transformerMu_);
                    std::vector<std::vector<float>> graphEmb;
                    transformerReply = transformer_.chat(text, graphContext,
                                                         graphEmb, maxTokens);
                    postInferenceMemoryTrim();
                  }
                } catch (...) {
                  transformerReply = json::object();
                }

                std::string reply = transformerReply.value("reply", "");
                if (!reply.empty()) {
                  auto reqEmb = textToMiniEmbedding(text, 64);
                  auto repEmb = textToMiniEmbedding(reply, 64);
                  json candidate =
                      json{{"source", backendMode},
                           {"reply", reply},
                           {"latency", transformerReply.value("latency", 0.0)},
                           {"affinity", cosineSim(reqEmb, repEmb)}};
                  (*payload)["sparkTransformerCandidates"] =
                      json::array({candidate});
                }
              }
            }

            /* v8.0 scopes: "evaluate" gates this SparkArray dispatch endpoint;
               "consensus" additionally gates the multi-round bigRounds path
               (falls back to single-round dispatch when only evaluate is on). */
            if (!sparkArrayScopeEnabled("evaluate")) {
              respondJson(cb, json{{"ok", false},
                                   {"error", "spark scope 'evaluate' is disabled"}},
                          drogon::k503ServiceUnavailable);
              return;
            }
            const bool consensusAllowed = sparkArrayScopeEnabled("consensus");
            json result = (bigRounds > 1 && consensusAllowed)
                              ? spark_->dispatchBig(*payload, opts)
                              : spark_->dispatch(*payload, opts);
            if (bigRounds > 1 && !consensusAllowed)
              result["consensusSkipped"] = true;
            if (!inferenceOptions.is_null())
              result["cognitionInferenceOptions"] = inferenceOptions;
            if (!cognitionEmotionTensor.is_null())
              result["cognitionEmotionTensor"] = cognitionEmotionTensor;
            if (!cognitionWorldEvidence.is_null() && !cognitionWorldEvidence.empty())
              result["cognitionWorldEvidence"] = cognitionWorldEvidence;
            if (!cognitionMixedModalOutputs.empty())
              result["cognitionMixedModalOutputs"] = cognitionMixedModalOutputs;
            respondJson(cb, json{{"ok", true}, {"result", result}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/learn/reinforce",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          if (rlDisabled_)
            return respondJson(cb,
                               json{{"ok", false}, {"error", "rl-disabled"}},
                               drogon::k503ServiceUnavailable);
          try {
            bool ok = true;
            json body = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");
            auto payload = std::make_shared<json>(body);
            int cycles = 3;
            if (payload && payload->contains("cycles")) {
              auto jsNumber = [&](const json &v, double fallback) -> double {
                if (v.is_number())
                  return v.get<double>();
                if (v.is_boolean())
                  return v.get<bool>() ? 1.0 : 0.0;
                if (v.is_string()) {
                  double out = 0.0;
                  if (parseNumberLikeJs(v.get<std::string>(), out))
                    return out;
                  return fallback;
                }
                return fallback;
              };
              double v = jsNumber((*payload)["cycles"], 3.0);
              if (std::isfinite(v))
                cycles = (v == 0.0) ? 3 : (int)v;
            }
            auto out = ensureRL()->learn(cycles);
            json bridge = bridgeLearnerResultToExternalBackend(
                "reinforcement", config_.transformerBackend, body, out);
            respondJson(cb, json{{"ok", true},
                                 {"result", out},
                                 {"externalBridge", bridge}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/learn/reinforce/latest",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          respondJson(
              cb, json{{"ok", true}, {"latest", rl_ ? rl_->latest() : json()}});
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/learn/gnn_ga",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          if (gnnGaDisabled_)
            return respondJson(
                cb, json{{"ok", false}, {"error", "gnn-ga-disabled"}},
                drogon::k503ServiceUnavailable);
          try {
            bool ok = true;
            json body = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");
            int generations = body.value("generations", 3);
            int population = body.value("population", 8);
            double residualWeight = body.value("residualWeight", 0.35);
            double mutationRate = body.value("mutationRate", 0.25);
            double mutationScale = body.value("mutationScale", 0.35);
            std::vector<std::string> samples;
            if (body.contains("samples") && body["samples"].is_array()) {
              for (auto &s : body["samples"])
                if (s.is_string())
                  samples.push_back(s.get<std::string>());
            }
            auto out = ensureGnnGa()->evolve(generations, population, samples,
                                             residualWeight, mutationRate,
                                             mutationScale);
            json bridge = bridgeLearnerResultToExternalBackend(
                "gnn-ga", config_.transformerBackend, body, out);
            respondJson(cb, json{{"ok", true},
                                 {"result", out},
                                 {"externalBridge", bridge}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/learn/gnn_ga/latest",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          respondJson(cb, json{{"ok", true},
                               {"latest", gnnGa_ ? gnnGa_->latest() : json()}});
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/learn/adversarial",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          if (advDisabled_)
            return respondJson(cb,
                               json{{"ok", false}, {"error", "adv-disabled"}},
                               drogon::k503ServiceUnavailable);
          try {
            bool ok = true;
            json body = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");
            auto payload = std::make_shared<json>(body);
            if (!payload || !payload->contains("samples") ||
                !(*payload)["samples"].is_array())
              return badRequest(cb, "samples required");
            if ((*payload)["samples"].empty())
              return badRequest(cb, "samples required");
            auto out = ensureADV()->attackAndDefend((*payload)["samples"]);
            json bridge = bridgeLearnerResultToExternalBackend(
                "adversarial", config_.transformerBackend, body, out);
            respondJson(cb, json{{"ok", true},
                                 {"result", out},
                                 {"externalBridge", bridge}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/learn/adversarial/latest",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          respondJson(cb, json{{"ok", true},
                               {"latest", adv_ ? adv_->latest() : json()}});
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/learn/thresholds",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json body = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          if (body.is_object()) {
            if (body.contains("rlEvery") && body["rlEvery"].is_number()) {
              double v = body["rlEvery"].get<double>();
              if (std::isfinite(v) && v > 0)
                dialogThresholds_.rlEvery = v;
            }
            if (body.contains("advEvery") && body["advEvery"].is_number()) {
              double v = body["advEvery"].get<double>();
              if (std::isfinite(v) && v > 0)
                dialogThresholds_.advEvery = v;
            }
            if (body.contains("gnnEvery") && body["gnnEvery"].is_number()) {
              double v = body["gnnEvery"].get<double>();
              if (std::isfinite(v) && v > 0)
                dialogThresholds_.gnnEvery = v;
            }
          }
          respondJson(cb,
                      json{{"ok", true},
                           {"thresholds",
                            json{{"rlEvery", dialogThresholds_.rlEvery},
                                 {"advEvery", dialogThresholds_.advEvery},
                                 {"gnnEvery", dialogThresholds_.gnnEvery}}}});
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/memebarrier/start",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          try {
            bool ok = true;
            json body = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");
            double th = getModelDefaults().maliciousThreshold;
            if (body.contains("maliciousThreshold") &&
                body["maliciousThreshold"].is_number()) {
              th = body["maliciousThreshold"].get<double>();
            }
            auto rt = std::dynamic_pointer_cast<RuntimeState>(
                pool_->getActive()->runtime());
            if (!rt)
              return respondJson(
                  cb,
                  json{{"ok", false},
                       {"error",
                        "memebarrier not supported on current backend"}},
                  drogon::k400BadRequest);
            if (!barrier_)
              barrier_ = std::make_shared<MemeBarrier>(rt);
            barrier_->setThreshold(th);
            barrier_->start();
            respondJson(cb, json{{"ok", true},
                                 {"running", true},
                                 {"threshold", barrier_->threshold()}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/memebarrier/stop",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          try {
            if (barrier_)
              barrier_->stop();
            respondJson(cb, json{{"ok", true}, {"running", false}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/memebarrier/stats",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          try {
            json stats;
            if (barrier_) {
              auto s = barrier_->getStats();
              stats = json{{"scans", s.scans},
                           {"isolated", s.isolated},
                           {"lastScanTime", s.lastScanTime},
                           {"lastIsolated", s.lastIsolated},
                           {"evaluated", s.evaluated},
                           {"candidates", s.candidates},
                           {"pointCount", s.pointCount},
                           {"lastScanMs", s.lastScanMs},
                           {"avgScore", s.avgScore},
                           {"maxScore", s.maxScore},
                           {"threshold", s.lastThreshold}};
            }
            respondJson(cb, json{{"ok", true}, {"stats", stats}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Get});
    drogon::app().registerHandler(
        "/api/model/params",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          if (req->method() == drogon::Get) {
            respondJson(
                cb,
                json{{"ok", true},
                     {"params", pool_->getActive()->runtime()->cloneParams()}});
          } else if (req->method() == drogon::Post) {
            bool ok = true;
            json body = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");
            pool_->getActive()->applyParams(body);
            respondJson(
                cb,
                json{{"ok", true},
                     {"params", pool_->getActive()->runtime()->cloneParams()}});
          }
        },
        {drogon::Get, drogon::Post});

    drogon::app().registerHandler(
        "/api/model/params/reset",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          json defaults =
              json{{"decayFactor", getModelDefaults().decayFactor},
                   {"maxMemeWords", getModelDefaults().maxMemeWords},
                   {"minOverlapThreshold", getModelDefaults().minOverlapThreshold},
                   {"memeNgramMin", getModelDefaults().memeNgramMin},
                   {"memeNgramMax", getModelDefaults().memeNgramMax},
                   {"maliciousThreshold", getModelDefaults().maliciousThreshold},
                   {"learningIterations", getModelDefaults().learningIterations},
                   {"iteration", getModelDefaults().iteration},
                   {"threshold", getModelDefaults().threshold},
                   {"decay", getModelDefaults().decay},
                   {"decayK", getModelDefaults().decayK},
                   {"maxLen", getModelDefaults().maxLen},
                   {"edgeWeight", getModelDefaults().edgeWeight},
                   {"activationType", getModelDefaults().activationType},
                   {"transferType", getModelDefaults().transferType},
                   {"activationCustom", getModelDefaults().activationCustom},
                   {"transferCustom", getModelDefaults().transferCustom},
                   {"mappingDepth", getModelDefaults().mappingDepth},
                   {"reflectionTopMemes", getModelDefaults().reflectionTopMemes},
                   {"reflectionTopWords", getModelDefaults().reflectionTopWords},
                   {"reflectionMinScore", getModelDefaults().reflectionMinScore}};
          pool_->getActive()->applyParams(defaults);
          respondJson(cb, json{{"ok", true},
                               {"params",
                                pool_->getActive()->runtime()->cloneParams()}});
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/array/layers",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          json history = json::array();
          auto &h = spark_->history();
          int start = (int)h.size() > 20 ? (int)h.size() - 20 : 0;
          for (int i = start; i < (int)h.size(); i++)
            history.push_back(h[i]);
          respondJson(cb, json{{"ok", true},
                               {"layers", spark_->getLayers()},
                               {"history", history}});
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/array/layers",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json body = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          try {
            spark_->updateLayers(body.value("layers", json::array()));
            json scopesView = phoenix::cfgOr<nlohmann::json>("spark.scopes", nlohmann::json::array());
            respondJson(cb,
                        json{{"ok", true}, {"layers", spark_->getLayers()},
                             {"scopes", scopesView}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k400BadRequest);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/array/history",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          json history = json::array();
          auto &h = spark_->history();
          int start = (int)h.size() > 20 ? (int)h.size() - 20 : 0;
          for (int i = start; i < (int)h.size(); i++)
            history.push_back(h[i]);
          respondJson(cb, json{{"ok", true}, {"history", history}});
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/system/status",
        [this](const drogon::HttpRequestPtr &,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          /* Bounded status assembly (incident 2026-11-24): the metrics and
             params snapshots no longer take stateMu_, so this handler cannot
             queue behind a long chat mapping or a rotation DB import.  The
             budget is a defensive deadline: if anything still overruns it we
             return the same shape with degraded=true instead of hanging. */
          const phoenix::sysstatus::StatusBudget budget(1000);
          json out;
          bool degraded = false;
          std::string degradedReason;
          const auto now = std::chrono::steady_clock::now();
          const auto uptime =
              std::chrono::duration_cast<std::chrono::duration<double>>(
                  now - startedAt_)
                  .count();
          out["ok"] = true;
          out["version"] = phoenix::PHOENIX_VERSION_STRING;
          out["codename"] = phoenix::PHOENIX_CODENAME;
          out["uptime"] = uptime;
          out["load"] = getLoadAvg();
          out["processCpuPercent"] = getProcessCpuPercent();
          out["memory"] = getMemoryUsage();
          out["controllers"] = json::array();
          try {
            out["controllers"] = pool_->listMetrics();
          } catch (const std::exception &e) {
            degraded = true;
            degradedReason = std::string("listMetrics:") + e.what();
          }
          out["groups"] = json::array();
          try {
            for (auto &gid : pool_->listGroupIds()) {
              out["groups"].push_back(
                  {{"gid", gid},
                   {"controllers", pool_->listControllersInGroup(gid)}});
            }
          } catch (const std::exception &e) {
            degraded = true;
            if (degradedReason.empty())
              degradedReason = std::string("groups:") + e.what();
          }
          out["rotation"] =
              json{{"running", rotation_ ? rotation_->running() : false},
                   {"cycleMs", rotation_ ? rotation_->cycleMs() : 0}};
          out["redis"] =
              json{{"channel", redis_ ? redis_->channel() : std::string("")}};
          /* v10.2 UI status panel: window-5 row-channel state.  The counters
             are recorded by poolPayloadUnitRows() in the split client; the
             config fields say what SHOULD happen when rows arrive.  Read-only,
             no locks, no behavior change. */
          out["window5"] = json{
              {"unitPosition",
               phoenix::cfgOr<std::string>("io.matrix.unitPosition",
                                           std::string("instruction_head"))},
              {"splitWhenUnits",
               phoenix::cfgOr<bool>("main.inference.splitWhenUnits", true)},
              {"send128",
               phoenix::cfgOr<bool>("io.decomp.send128", false)},
              {"softPositions",
               phoenix::cfgOr<int>("io.matrix.softPositions", 8)},
              {"requireDelivery",
               phoenix::cfgOr<bool>("io.matrix.requireDelivery", false)},
              {"unitPipeline", phoenix::ui_status::unitPipelineJson()}};
          if (budget.exceeded()) {
            degraded = true;
            if (degradedReason.empty())
              degradedReason = "deadline-1000ms";
          }
          if (degraded) {
            out = phoenix::sysstatus::markDegraded(out, degradedReason);
            if (logger_.enabled())
              logger_.log(LoggerCXX::Type::WARNING,
                          std::string("[sysstatus] degraded reason=") +
                              degradedReason + " elapsedMs=" +
                              std::to_string(budget.elapsedMs()));
          } else {
            out = phoenix::sysstatus::markHealthy(out);
          }
          respondJson(cb, out);
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/system/config",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          json cfg;
          cfg["groupCount"] = config_.groupCount;
          cfg["groupSize"] = config_.groupSize;
          cfg["sparkNumAI"] = config_.sparkNumAI;
          cfg["sparkBudget"] = config_.sparkBudget;
          cfg["groupIds"] = pool_->listGroupIds();
          cfg["gatewayHost"] = config_.gatewayHost;
          cfg["portGateway"] = config_.portGateway;
          cfg["portStudy"] = config_.portStudy;
          respondJson(cb, json{{"ok", true}, {"config", cfg}});
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/world/status",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          if (!worldModel_)
            return respondJson(
                cb, json{{"ok", false}, {"error", "world model unavailable"}});
          respondJson(cb,
                      json{{"ok", true}, {"status", worldModel_->status()}});
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/world/config",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          json out;
          out["ok"] = true;
          out["worldModelEnabled"] = (worldModel_ != nullptr);
          out["cognitionAutonomyEnabled"] = cognitionAutonomyEnabled_;
          out["ingestEnabled"] = (worldModel_ != nullptr);
          respondJson(cb, out);
        },
        {drogon::Get});

    /* v8.0 world model API completion: the predictive loop (expectedNextState
       + alignment calibration) was implemented internally but never exposed;
       these routes open it for the autonomy stack and external callers. */
    drogon::app().registerHandler(
        "/api/world/state/{sessionId}",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb,
               const std::string &sessionId) {
          if (!authOK(req))
            return unauthorized(cb);
          if (!worldModel_)
            return respondJson(cb, json{{"ok", false}, {"error", "world model unavailable"}});
          respondJson(cb, worldModel_->sessionState(sessionId, 12));
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/world/predict/{sessionId}",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb,
               const std::string &sessionId) {
          if (!authOK(req))
            return unauthorized(cb);
          if (!worldModel_)
            return respondJson(cb, json{{"ok", false}, {"error", "world model unavailable"}});
          json state = worldModel_->sessionState(sessionId, 4);
          json prediction = state.value("prediction", json::object());
          respondJson(cb, json{{"ok", true},
                               {"sessionId", sessionId},
                               {"prediction", prediction}});
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/world/evidence",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          if (!worldModel_)
            return respondJson(cb, json{{"ok", false}, {"error", "world model unavailable"}});
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          respondJson(cb, worldModel_->ingestEvidence(payload));
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/world/reset",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          if (!worldModel_)
            return respondJson(cb, json{{"ok", false}, {"error", "world model unavailable"}});
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          const std::string sid = payload.value("sessionId", std::string());
          if (sid.empty())
            return badRequest(cb, "sessionId required");
          respondJson(cb, json{{"ok", true},
                               {"reset", worldModel_->resetSession(sid)}});
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/groups",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          json out;
          out["ok"] = true;
          out["groupSize"] = config_.groupSize;
          out["groupCount"] = config_.groupCount;
          out["groups"] = json::array();
          for (auto &gid : pool_->listGroupIds()) {
            out["groups"].push_back(
                {{"gid", gid},
                 {"controllers", pool_->listControllersInGroup(gid)}});
          }
          respondJson(cb, out);
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/groups/{1}/metrics",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb,
               const std::string &gid) {
          if (!authOK(req))
            return unauthorized(cb);
          auto list = pool_->listControllersInGroup(gid);
          if (list.empty())
            return respondJson(
                cb, json{{"ok", false}, {"error", "group-not-found"}},
                drogon::k404NotFound);
          json metrics = json::array();
          if (isGroupProc()) {
            for (auto &name : list) {
              (void)name;
              metrics.push_back(json::object());
            }
          } else {
            for (auto &name : list) {
              auto ctrl = pool_->getByName(name);
              if (ctrl)
                metrics.push_back(ctrl->metrics());
            }
          }
          respondJson(
              cb, json{{"ok", true}, {"gid", gid}, {"controllers", metrics}});
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/system/ai/{1}",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb,
               const std::string &name) {
          if (!authOK(req))
            return unauthorized(cb);
          auto ctrl = pool_->getByName(name);
          if (!ctrl)
            return respondJson(
                cb, json{{"ok", false}, {"error", "Controller not found"}},
                drogon::k404NotFound);
          if (isGroupProc()) {
            respondJson(cb, json{{"ok", true}, {"controller", json::object()}});
          } else {
            respondJson(cb,
                        json{{"ok", true}, {"controller", ctrl->metrics()}});
          }
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/shards",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          respondJson(cb, json{{"ok", true}, {"shards", shards_->metrics()}});
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/study/enqueue",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json body = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          if (!body.contains("text") || !jsTruthy(body["text"]))
            return badRequest(cb, "text required");
          json doc{{"text", body["text"]}, {"queuedAt", nowEpochMs()}};
          if (study_)
            study_->enqueueDocument(doc);
          respondJson(cb, json{{"ok", true}});
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/corpus/ingest",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          if (!payload.contains("text") || !jsTruthy(payload["text"]))
            return badRequest(cb, "text required");
          try {
            auto results = pool_->ingestDocument(payload);
            if (payload.value("enqueueStudy", false) && study_) {
              study_->enqueueDocument(payload);
            }
            respondJson(cb, json{{"ok", true}, {"results", results}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/corpus/forget",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          try {
            bool ok = true;
            json payload = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");
            auto results = pool_->forgetMemes(payload);
            respondJson(cb, json{{"ok", true}, {"results", results}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/corpus/online",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          try {
            bool ok = true;
            json payload = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");
            std::string query = payload.value("query", "");
            json tokens = payload.value("tokens", json::array());
            if (query.empty() && (!tokens.is_array() || tokens.empty()))
              return badRequest(cb, "query or tokens required");
            auto result =
                pool_->onlineResearch(!query.empty() ? json(query) : tokens,
                                      payload.value("options", json::object()));
            respondJson(cb, json{{"ok", true}, {"result", result}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/corpus/crawl",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          std::string url = trimString(payload.value("startUrl", ""));
          if (url.empty())
            return badRequest(cb, "startUrl required");
          json options = payload.value("options", json::object());
          json crawl = json{{"startUrl", url}};
          if (options.is_object()) {
            for (auto it = options.begin(); it != options.end(); ++it) {
              crawl[it.key()] = it.value();
            }
          }
          json result = pool_->getActive()->runtime()->onlineLookup(
              url, json{{"mode", "crawl"}, {"crawl", crawl}});
          json ingested = nullptr;
          if (payload.value("ingest", false)) {
            json details = json::array();
            int docsCount = 0;
            for (auto &p : result.value("pages", json::array())) {
              std::string text = p.value("text", "");
              if (text.empty())
                continue;
              std::string source =
                  payload.value("source", p.value("url", "crawl"));
              json doc{{"text", text}, {"source", source}};
              std::string gid = payload.value("groupId", "");
              json r = gid.empty() ? pool_->ingestDocument(doc)
                                   : pool_->ingestDocumentToGroup(gid, doc);
              details.push_back(json{{"source", source}, {"result", r}});
              docsCount++;
              if (docsCount >= 20)
                break;
            }
            ingested = json{{"docs", docsCount}, {"details", details}};
          }
          respondJson(
              cb,
              json{{"ok", true}, {"result", result}, {"ingested", ingested}});
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/search/config",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          try {
            auto runtime = pool_->getActive()->runtime();
            respondJson(
                cb, json{{"ok", true}, {"config", runtime->getSearchConfig()}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/search/config",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          try {
            bool ok = true;
            json payload = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");
            auto runtime = pool_->getActive()->runtime();
            auto next = runtime->setSearchConfig(payload);
            respondJson(cb, json{{"ok", true}, {"config", next}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Put});

    drogon::app().registerHandler(
        "/api/search/endpoints/add",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          try {
            bool ok = true;
            json payload = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");
            std::string url = trimString(payload.value("url", ""));
            if (url.empty())
              return badRequest(cb, "url required");
            auto runtime = pool_->getActive()->runtime();
            auto cfg = runtime->getSearchConfig();
            std::unordered_set<std::string> uniq;
            json endpoints = json::array();
            for (auto &e : cfg.value("endpoints", json::array())) {
              if (e.is_string() && uniq.insert(e.get<std::string>()).second)
                endpoints.push_back(e);
            }
            if (uniq.insert(url).second)
              endpoints.push_back(url);
            auto next =
                runtime->setSearchConfig(json{{"endpoints", endpoints}});
            respondJson(cb, json{{"ok", true}, {"config", next}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/search/endpoints/remove",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          try {
            bool ok = true;
            json payload = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");
            std::string url = trimString(payload.value("url", ""));
            if (url.empty())
              return badRequest(cb, "url required");
            auto runtime = pool_->getActive()->runtime();
            auto cfg = runtime->getSearchConfig();
            json endpoints = json::array();
            for (auto &e : cfg.value("endpoints", json::array())) {
              if (e.is_string() && e.get<std::string>() != url)
                endpoints.push_back(e);
            }
            json patch{{"endpoints", endpoints}};
            if (cfg.value("active", "") == url)
              patch["active"] = endpoints.empty() ? "" : endpoints[0];
            auto next = runtime->setSearchConfig(patch);
            respondJson(cb, json{{"ok", true}, {"config", next}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/export/graph",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          try {
            bool ok = true;
            json body = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");
            json opts{{"seeds", body.value("seeds", json())},
                      {"radius", body.value("radius", json())},
                      {"file", body.value("file", json())}};
            auto runtime = pool_->getActive()->runtime();
            auto outFile = runtime->exportGraphToFile(opts);
            auto content = readTextFile(outFile);
            respondJson(cb, json{{"ok", true},
                                 {"file", outFile.filename().string()},
                                 {"path", outFile.string()},
                                 {"content", content}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/export/graph/group",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          try {
            bool ok = true;
            json payload = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");
            std::string gid = trimString(payload.value("groupId", ""));
            if (gid.empty())
              return badRequest(cb, "groupId required");
            auto list = pool_->listControllersInGroup(gid);
            if (list.empty())
              return respondJson(
                  cb, json{{"ok", false}, {"error", "group-not-found"}},
                  drogon::k404NotFound);
            auto ctrl = pool_->getByName(list.front());
            if (!ctrl)
              return respondJson(
                  cb, json{{"ok", false}, {"error", "controller-not-found"}},
                  drogon::k404NotFound);
            json opts{{"seeds", payload.value("seeds", json())},
                      {"radius", payload.value("radius", json())},
                      {"file", payload.value("file", json())}};
            auto outFile = ctrl->runtime()->exportGraphToFile(opts);
            auto content = readTextFile(outFile);
            respondJson(cb, json{{"ok", true},
                                 {"groupId", gid},
                                 {"file", outFile.filename().string()},
                                 {"path", outFile.string()},
                                 {"content", content}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/robots/retrain",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          auto routeStarted = std::chrono::steady_clock::now();
          auto finalizeMetric = [&](bool okFlag) {
            auto elapsed =
                std::chrono::duration_cast<std::chrono::milliseconds>(
                    std::chrono::steady_clock::now() - routeStarted)
                    .count();
            recordRouteMetric("/api/robots/retrain", elapsed, okFlag);
          };
          if (!authOK(req)) {
            finalizeMetric(false);
            return unauthorized(cb);
          }
          try {
            bool ok = true;
            json options = parseRequestBody(req, ok);
            if (!ok) {
              finalizeMetric(false);
              return badRequest(cb, "invalid json");
            }
            json files = json();
            if (options.contains("files")) {
              if (options["files"].is_array()) {
                files = options["files"];
              } else if (options["files"].is_string()) {
                std::string f = trimString(options["files"].get<std::string>());
                if (!f.empty())
                  files = json::array({f});
              }
            }
            bool shuffle = options.contains("shuffle")
                               ? jsTruthy(options["shuffle"])
                               : false;
            int64_t limit = 2000;
            int64_t offset = 0;
            int64_t limitCap = getRobotsRetrainLimitCap();
            int64_t batchSize = getRobotsRetrainBatchDefault();
            int64_t batchCharsBudget = getRobotsRetrainBatchCharsBudget();
            int64_t docMaxChars = getRobotsRetrainDocMaxChars();
            int64_t docMaxTokens = getRobotsRetrainDocMaxTokens();
            std::string parseErr;
            if (!parseBoundedInt64(options, "limit", 1, limitCap, limit,
                                   parseErr, false)) {
              finalizeMetric(false);
              return badRequest(cb, parseErr);
            }
            if (!parseBoundedInt64(options, "offset", 0, 1000000000LL, offset,
                                   parseErr, false)) {
              finalizeMetric(false);
              return badRequest(cb, parseErr);
            }
            if (!parseBoundedInt64(options, "batchSize", 64, 5000, batchSize,
                                   parseErr, false)) {
              finalizeMetric(false);
              return badRequest(cb, parseErr);
            }
            batchSize = std::min(batchSize, limit);
            if (retrainTrace_) {
              appendFatalLog(std::string("retrain-start limit=") +
                             std::to_string(limit) +
                             " offset=" + std::to_string(offset) +
                             " batch=" + std::to_string(batchSize));
            }
            uint64_t monitorId = beginTrainMonitor(
                "/api/robots/retrain",
                json{{"limit", limit},
                     {"offset", offset},
                     {"shuffle", shuffle},
                     {"enqueueStudy", options.value("enqueueStudy", false)}});
            touchTrainMonitor("collect-documents", 0, 0, 0, 0);
            auto runtime = pool_->getActive()->runtime();
            int64_t remaining = limit;
            int64_t cursorOffset = offset;
            int64_t collected = 0;
            int64_t batchIndex = 0;
            int64_t ingested = 0;
            int64_t memes = 0;
            int64_t edges = 0;
            int64_t failed = 0;
            uint64_t totalChars = 0;
            double avgDocChars = 1200.0;
            bool anyDocs = false;
            auto groups = pool_->listGroupIds();
            while (remaining > 0) {
              batchIndex++;
              int64_t take = std::min(batchSize, remaining);
              if (batchCharsBudget > 0) {
                double safeAvg = std::max(64.0, avgDocChars);
                int64_t byChars =
                    (int64_t)std::floor((double)batchCharsBudget / safeAvg);
                byChars = std::max<int64_t>(32, byChars);
                take = std::max<int64_t>(1, std::min<int64_t>(take, byChars));
              }
              json collect = json::object();
              collect["limit"] = take;
              collect["offset"] = cursorOffset;
              collect["shuffle"] = shuffle;
              if (files.is_array() && !files.empty())
                collect["files"] = files;

              auto docs = runtime->collectRobotsDocuments(collect);
              if (docs.empty()) {
                break;
              }
              uint64_t batchChars = 0;
              for (const auto &doc : docs)
                batchChars += (uint64_t)doc.text.size();
              double batchAvg =
                  docs.empty() ? avgDocChars
                               : ((double)batchChars / (double)docs.size());
              if (std::isfinite(batchAvg) && batchAvg > 0.0)
                avgDocChars = avgDocChars * 0.75 + batchAvg * 0.25;
              anyDocs = true;
              collected += (int64_t)docs.size();
              touchTrainMonitor("collect-documents", (uint64_t)limit,
                                (uint64_t)collected, 0, totalChars);

              for (auto &doc : docs) {
                std::string docText = doc.text;
                if ((int64_t)docText.size() > docMaxChars)
                  docText.resize((size_t)docMaxChars);
                std::vector<std::string> docTokens = doc.tokens;
                if ((int64_t)docTokens.size() > docMaxTokens)
                  docTokens.resize((size_t)docMaxTokens);
                if (docText.empty() && docTokens.empty())
                  continue;

                totalChars += (uint64_t)docText.size();
                json j{{"text", docText},
                       {"tokens", docTokens},
                       {"source", doc.source},
                       {"file", doc.file},
                       {"id", doc.id}};
                std::string sourceKey =
                    !doc.source.empty()
                        ? doc.source
                        : (!doc.file.empty() ? doc.file : doc.id);
                std::string key = sourceKey + "|" + docText.substr(0, 256);
                int gi = groups.empty()
                             ? 0
                             : (int)(hashStrSimple(key) % groups.size());
                std::string target = groups.empty() ? "" : groups[gi];
                json result = target.empty()
                                  ? pool_->ingestDocument(j)
                                  : pool_->ingestDocumentToGroup(target, j);
                ingested++;
                if (result.is_array()) {
                  for (auto &item : result) {
                    bool okItem = item.is_object() ? item.value("ok", true)
                                                   : jsTruthy(item);
                    if (okItem && item.is_object()) {
                      memes += item.value("memes", 0);
                      edges += item.value("edges", 0);
                    } else if (!okItem) {
                      failed++;
                    }
                  }
                } else {
                  bool okItem = result.is_object() ? result.value("ok", true)
                                                   : jsTruthy(result);
                  if (okItem && result.is_object()) {
                    memes += result.value("memes", 0);
                    edges += result.value("edges", 0);
                  } else if (!okItem) {
                    failed++;
                  }
                }
                if (options.value("enqueueStudy", false) && study_)
                  study_->enqueueDocument(j);
                if ((ingested % 64) == 0) {
                  touchTrainMonitor("ingest-progress", (uint64_t)limit,
                                    (uint64_t)ingested, 0, totalChars);
                }
              }

              cursorOffset += (int64_t)docs.size();
              remaining -= (int64_t)docs.size();
              if (retrainTrace_ && (batchIndex % 10 == 0)) {
                appendFatalLog(std::string("retrain-progress batch=") +
                               std::to_string(batchIndex) + " take=" +
                               std::to_string(take) + " avgDocChars=" +
                               std::to_string((int64_t)avgDocChars) +
                               " collected=" + std::to_string(collected) +
                               " ingested=" + std::to_string(ingested) +
                               " remaining=" + std::to_string(remaining));
              }
              if ((int64_t)docs.size() < take) {
                break;
              }
            }

            if (!anyDocs) {
              finishTrainMonitor(false,
                                 json{{"ok", false}, {"error", "no-documents"}},
                                 "no-documents");
              finalizeMetric(false);
              return respondJson(cb,
                                 json{{"ok", false},
                                      {"error", "no-documents"},
                                      {"monitorId", monitorId}},
                                 drogon::k404NotFound);
            }

            json out{{"ok", true},
                     {"ingested", ingested},
                     {"memes", memes},
                     {"edges", edges},
                     {"failedControllers", failed},
                     {"requestedLimit", limit},
                     {"limitCap", limitCap},
                     {"batchSize", batchSize},
                     {"monitorId", monitorId}};
            if (ingested < limit) {
              out["warning"] = "source exhausted before requested limit";
            } else {
              out["warning"] =
                  "requested limit reached; use offset for next batch";
            }
            finishTrainMonitor(true, out);
            if (retrainTrace_) {
              appendFatalLog(std::string("retrain-done ingested=") +
                             std::to_string(ingested) +
                             " failed=" + std::to_string(failed));
            }
            finalizeMetric(true);
            respondJson(cb, out);
          } catch (const std::bad_alloc &e) {
            finishTrainMonitor(false, json::object(),
                               std::string("bad_alloc: ") + e.what());
            if (retrainTrace_) {
              appendFatalLog(std::string("retrain-bad-alloc: ") + e.what());
            }
            logRouteError("/api/robots/retrain",
                          std::string("bad_alloc: ") + e.what());
            finalizeMetric(false);
            respondJson(cb,
                        json{{"ok", false},
                             {"error", "insufficient memory during retrain"}},
                        drogon::k500InternalServerError);
          } catch (const std::exception &e) {
            finishTrainMonitor(false, json::object(), e.what());
            if (retrainTrace_) {
              appendFatalLog(std::string("retrain-exception: ") + e.what());
            }
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
            finalizeMetric(false);
          } catch (...) {
            finishTrainMonitor(false, json::object(), "internal error");
            if (retrainTrace_) {
              appendFatalLog("retrain-exception: internal error");
            }
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
            finalizeMetric(false);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/robots/list",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          try {
            auto runtime = pool_->getActive()->runtime();
            respondJson(
                cb, json{{"ok", true},
                         {"directory", runtime->config().robotsDir.string()},
                         {"files", runtime->listRobotsFiles()}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/robots/ingest",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          try {
            bool ok = true;
            json options = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");
            json files = json();
            if (options.contains("files")) {
              if (options["files"].is_array()) {
                files = options["files"];
              } else if (options["files"].is_string()) {
                std::string f = trimString(options["files"].get<std::string>());
                if (!f.empty())
                  files = json::array({f});
              }
            }
            bool shuffle = options.contains("shuffle")
                               ? jsTruthy(options["shuffle"])
                               : false;
            json collect = json::object();
            if (options.contains("limit"))
              collect["limit"] = options["limit"];
            if (options.contains("offset"))
              collect["offset"] = options["offset"];
            collect["shuffle"] = shuffle;
            if (files.is_array() && !files.empty())
              collect["files"] = files;
            auto runtime = pool_->getActive()->runtime();
            auto docs = runtime->collectRobotsDocuments(collect);
            if (docs.empty())
              return respondJson(cb,
                                 json{{"ok", false}, {"error", "no-documents"}},
                                 drogon::k404NotFound);
            json summary = json::array();
            auto groups = pool_->listGroupIds();
            for (auto &doc : docs) {
              json j{{"text", doc.text},
                     {"tokens", doc.tokens},
                     {"source", doc.source},
                     {"file", doc.file},
                     {"id", doc.id}};
              std::string sourceKey =
                  !doc.source.empty() ? doc.source
                                      : (!doc.file.empty() ? doc.file : doc.id);
              std::string key = sourceKey + "|" + doc.text.substr(0, 256);
              int gi = groups.empty()
                           ? 0
                           : (int)(hashStrSimple(key) % groups.size());
              std::string target = groups.empty() ? "" : groups[gi];
              json result = target.empty()
                                ? pool_->ingestDocument(j)
                                : pool_->ingestDocumentToGroup(target, j);
              int docMemes = 0;
              int docEdges = 0;
              int docFailed = 0;
              if (result.is_array()) {
                for (auto &item : result) {
                  bool okItem = item.is_object() ? item.value("ok", true)
                                                 : jsTruthy(item);
                  if (okItem && item.is_object()) {
                    docMemes += item.value("memes", 0);
                    docEdges += item.value("edges", 0);
                  } else if (!okItem) {
                    docFailed++;
                  }
                }
              } else {
                bool okItem = result.is_object() ? result.value("ok", true)
                                                 : jsTruthy(result);
                if (okItem && result.is_object()) {
                  docMemes += result.value("memes", 0);
                  docEdges += result.value("edges", 0);
                } else if (!okItem) {
                  docFailed++;
                }
              }
              json item{{"id", doc.id},
                        {"source", doc.source},
                        {"file", doc.file},
                        {"tokens", (int)doc.tokens.size()},
                        {"memes", docMemes},
                        {"edges", docEdges},
                        {"failedControllers", docFailed}};
              summary.push_back(item);
              if (options.value("enqueueStudy", false) && study_)
                study_->enqueueDocument(j);
            }
            std::unordered_set<std::string> seen;
            json filesOut = json::array();
            bool nullAdded = false;
            for (auto &item : summary) {
              if (item.contains("file") && item["file"].is_string()) {
                std::string f = item["file"].get<std::string>();
                if (seen.insert(f).second)
                  filesOut.push_back(f);
              } else if (!nullAdded) {
                filesOut.push_back(nullptr);
                nullAdded = true;
              }
            }
            respondJson(cb, json{{"ok", true},
                                 {"ingested", (int)summary.size()},
                                 {"files", filesOut},
                                 {"summary", summary}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/tests/list",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          try {
            fs::path testsDir =
                pool_->getActive()->runtime()->config().testsDir;
            std::vector<std::string> names;
            if (fs::exists(testsDir)) {
              for (auto &entry : fs::directory_iterator(testsDir)) {
                if (!entry.is_regular_file())
                  continue;
                auto ext = entry.path().extension().string();
                std::string lowerExt;
                lowerExt.reserve(ext.size());
                for (char c : ext)
                  lowerExt.push_back(static_cast<char>(
                      std::tolower(static_cast<unsigned char>(c))));
                if (lowerExt == ".txt")
                  names.push_back(entry.path().filename().string());
              }
            }
            std::sort(names.begin(), names.end());
            json files = json::array();
            for (auto &n : names)
              files.push_back(n);
            respondJson(cb, json{{"ok", true},
                                 {"directory", testsDir.string()},
                                 {"files", files}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/tests/case",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          try {
            bool ok = true;
            json payload = parseRequestBody(req, ok);
            if (!ok)
              return badRequest(cb, "invalid json");
            std::function<std::string(const json &)> jsStringForJoin;
            std::function<std::string(const json &)> jsStringValue;
            jsStringForJoin = [&](const json &v) -> std::string {
              if (v.is_null())
                return "";
              if (v.is_string())
                return v.get<std::string>();
              if (v.is_boolean())
                return v.get<bool>() ? "true" : "false";
              if (v.is_number())
                return v.dump();
              if (v.is_array()) {
                std::string out;
                bool first = true;
                for (auto &item : v) {
                  if (!first)
                    out += ",";
                  first = false;
                  out += jsStringForJoin(item);
                }
                return out;
              }
              return "[object Object]";
            };
            jsStringValue = [&](const json &v) -> std::string {
              if (v.is_null())
                return "null";
              if (v.is_string())
                return v.get<std::string>();
              if (v.is_boolean())
                return v.get<bool>() ? "true" : "false";
              if (v.is_number())
                return v.dump();
              if (v.is_array())
                return jsStringForJoin(v);
              return "[object Object]";
            };
            json nameVal = payload.contains("name") ? payload["name"] : json();
            json contentVal =
                payload.contains("content") ? payload["content"] : json();
            std::string nameRaw =
                trimString(jsTruthy(nameVal) ? jsStringValue(nameVal) : "");
            std::string content =
                jsTruthy(contentVal) ? jsStringValue(contentVal) : "";
            if (nameRaw.empty())
              return badRequest(cb, "name required");
            std::string safe;
            safe.reserve(nameRaw.size());
            for (char c : nameRaw) {
              if (std::isalnum(static_cast<unsigned char>(c)) || c == '.' ||
                  c == '_' || c == '-')
                safe.push_back(c);
              else
                safe.push_back('_');
            }
            auto lower = safe;
            std::transform(lower.begin(), lower.end(), lower.begin(),
                           [](unsigned char c) {
                             return static_cast<char>(std::tolower(c));
                           });
            if (lower.size() < 4 || lower.substr(lower.size() - 4) != ".txt")
              safe += ".txt";
            fs::path testsDir =
                pool_->getActive()->runtime()->config().testsDir;
            ensureDir(testsDir);
            fs::path filePath = testsDir / safe;
            std::ofstream ofs(filePath, std::ios::binary);
            ofs << content;
            respondJson(cb, json{{"ok", true},
                                 {"file", safe},
                                 {"path", filePath.string()}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/tests/refresh",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          try {
            fs::path testsDir =
                pool_->getActive()->runtime()->config().testsDir;
            bool refreshed = false;
            if (rl_) {
              try {
                rl_->refreshTests(testsDir);
                refreshed = true;
              } catch (...) {
                try {
                  rl_->setTestsDir(testsDir);
                  refreshed = true;
                } catch (...) {
                }
              }
            } else {
              auto factory = module_mount::ModuleRegistry::instance()
                                 .reinforcementLearnerFactory();
              if (factory)
                rl_ = factory(pool_, testsDir);
              else
                rl_ = std::make_shared<ReinforcementLearner>(pool_, testsDir);
              refreshed = true;
            }
            respondJson(cb, json{{"ok", true},
                                 {"refreshed", refreshed},
                                 {"testsDir", testsDir.string()}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          } catch (...) {
            respondJson(cb, json{{"ok", false}, {"error", "internal error"}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/snapshots",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          respondJson(cb, json{{"ok", true}, {"list", snapshots_->list()}});
        },
        {drogon::Get});

    drogon::app().registerHandler(
        "/api/snapshots/create",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (!authOK(req))
            return unauthorized(cb);
          bool ok = true;
          json payload = parseRequestBody(req, ok);
          if (!ok)
            return badRequest(cb, "invalid json");
          std::string name = payload.value("name", "manual");
          auto file = snapshots_->create(name);
          respondJson(cb,
                      json{{"ok", true}, {"file", file.filename().string()}});
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/snapshots/restore/{1}",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb,
               const std::string &id) {
          if (!authOK(req))
            return unauthorized(cb);
          try {
            snapshots_->restore(id);
            respondJson(cb, json{{"ok", true}});
          } catch (const std::exception &e) {
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k404NotFound);
          }
        },
        {drogon::Post});

    drogon::app().registerHandler(
        "/api/snapshots/{1}",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb,
               const std::string &id) {
          if (!authOK(req))
            return unauthorized(cb);
          snapshots_->remove(id);
          respondJson(cb, json{{"ok", true}});
        },
        {drogon::Delete});

    // /context/reset endpoint for cross-session learning
    std::cout << "[gateway] Registering /context/reset handler" << std::endl;
    drogon::app().registerHandler(
        "/context/reset",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (config_.httpLog)
            std::cout << "[gateway] ENTER /context/reset" << std::endl;
          try {
            auto jsonObj = req->getJsonObject();
            if (!jsonObj || !jsonObj->isMember("sessionId")) {
              respondJson(cb,
                          nlohmann::json{{"ok", false}, {"error", "Missing sessionId"}},
                          drogon::k400BadRequest);
              return;
            }
            const std::string sessionId = (*jsonObj)["sessionId"].asString();
            try {
              phoenix::memory::ScopedTrainableMemory::instance().releaseChat(
                  sessionId);
            } catch (...) {
            }
            bool removed = contextService_.reset(sessionId);
            respondJson(cb,
                        nlohmann::json{{"ok", true},
                             {"sessionId", sessionId},
                             {"removed", removed}},
                        drogon::k200OK);
          } catch (const std::exception &e) {
            logRouteError("/context/reset", e.what());
            respondJson(cb, nlohmann::json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Post});

    // /context/knowledge endpoint for cross-session learning status
    std::cout << "[gateway] Registering /context/knowledge handler"
              << std::endl;
    drogon::app().registerHandler(
        "/context/knowledge",
        [this](const drogon::HttpRequestPtr &req,
               std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
          if (config_.httpLog)
            std::cout << "[gateway] ENTER /context/knowledge" << std::endl;
          try {
            auto status = contextService_.knowledgeStatus();
            respondJson(cb, status, drogon::k200OK);
          } catch (const std::exception &e) {
            logRouteError("/context/knowledge", e.what());
            respondJson(cb, json{{"ok", false}, {"error", e.what()}},
                        drogon::k500InternalServerError);
          }
        },
        {drogon::Get});

    /* Dual CRUD: module-internal resources (auth + registry). */
    phoenix::util::installBuiltinModuleResources();
    {
      phoenix::util::CrudHttpConfig crudHttp;
      crudHttp.enabled = true;
      crudHttp.acceptLocalToken = acceptLocalToken_;
      crudHttp.token = phoenix::cfgOr<std::string>("crud.http.token", std::string());
      phoenix::util::setCrudHttpConfig(crudHttp);
      phoenix::util::setPublicConfig(json{
          {"gatewayHost", phoenix::cfgOr<std::string>("api.gatewayHost", std::string("127.0.0.1"))},
          {"gatewayPort", phoenix::cfgOr<std::string>("api.gatewayPort", std::string("5080"))},
          {"addonsAutoloadDir", phoenix::cfgOr<std::string>("addons.autoloadDir", std::string())},
          {"pluginOffers", phoenix::cfgOr<bool>("mission.pluginOffers", false)}});
    }
    auto runCrud = [this](const drogon::HttpRequestPtr &req,
                          std::function<void(const drogon::HttpResponsePtr &)> &&cb) {
      if (!authOK(req))
        return unauthorized(cb);
      bool ok = true;
      json body = parseRequestBody(req, ok);
      if (!ok)
        body = json::object();
      std::string method = "GET";
      if (req->method() == drogon::Post)
        method = "POST";
      else if (req->method() == drogon::Put)
        method = "PUT";
      else if (req->method() == drogon::Patch)
        method = "PATCH";
      else if (req->method() == drogon::Delete)
        method = "DELETE";
      std::string path = std::string(req->path());
      auto reply = phoenix::util::handleExternalCrud(
          method, path, req->getHeader("authorization"), body);
      drogon::HttpStatusCode code = drogon::k200OK;
      if (reply.httpStatus == 201)
        code = drogon::k201Created;
      else if (reply.httpStatus == 400)
        code = drogon::k400BadRequest;
      else if (reply.httpStatus == 401)
        code = drogon::k401Unauthorized;
      else if (reply.httpStatus == 403)
        code = drogon::k403Forbidden;
      else if (reply.httpStatus == 404)
        code = drogon::k404NotFound;
      else if (reply.httpStatus == 405)
        code = drogon::k405MethodNotAllowed;
      else if (reply.httpStatus >= 500)
        code = drogon::k500InternalServerError;
      json out = reply.data.is_object() ? reply.data : json::object();
      out["ok"] = reply.ok;
      if (!reply.error.empty())
        out["error"] = reply.error;
      respondJson(cb, out, code);
    };
    drogon::app().registerHandler(
        "/api/modules/{moduleId}/resources/{type}",
        [runCrud](const drogon::HttpRequestPtr &req,
                  std::function<void(const drogon::HttpResponsePtr &)> &&cb,
                  const std::string &, const std::string &) {
          runCrud(req, std::move(cb));
        },
        {drogon::Get, drogon::Post, drogon::Put, drogon::Patch, drogon::Delete});
    drogon::app().registerHandler(
        "/api/modules/{moduleId}/resources/{type}/{id}",
        [runCrud](const drogon::HttpRequestPtr &req,
                  std::function<void(const drogon::HttpResponsePtr &)> &&cb,
                  const std::string &, const std::string &, const std::string &) {
          runCrud(req, std::move(cb));
        },
        {drogon::Get, drogon::Post, drogon::Put, drogon::Patch, drogon::Delete});
  }

  void onDialogCompleted(const json &result, const json &payload) {
    try {
      dialogCounters_.total += 1;
      if (logger_.enabled()) {
        logger_.log(LoggerCXX::Type::LOG,
                    buildDialogContextLog(result, payload));
        if (logger_.mode() == LoggerCXX::Mode::Debug) {
          logger_.log(LoggerCXX::Type::COMPUTE, buildComputeRouteLog(result));
          logger_.log(LoggerCXX::Type::MONITORING, buildMonitoringLog());
        }
      }
      if (!dialogLearningEnabled_)
        return;

      if (dialogAsyncInFlight_.load(std::memory_order_relaxed) >=
          std::max(1, dialogAsyncLimit_))
        return;

      std::string guardText =
          payload.value("text", payload.value("message", ""));
      int guardTokens = roughTokenCount(guardText);
      std::string guardReply = result.value("reply", "");
      bool guardLongQuery = result.value("longQuerySafeMode", false);
      std::transform(guardReply.begin(), guardReply.end(), guardReply.begin(),
                     [](unsigned char c) { return (char)std::tolower(c); });
      if (guardLongQuery || guardReply == "disconnected" ||
          guardText.size() >= 180 || guardTokens >= 16)
        return;

      try {
        json wrapped = json{{"payload", payload}, {"result", result}};
        pool_->getActive()->runtime()->learnFromDialog(wrapped, json());
      } catch (...) {
      }

      try {
        std::string text = payload.value("text", payload.value("message", ""));
        std::string reply = result.value("reply", "");
        std::string graphContext = result.value("graphContext", "");
        if (!text.empty() && !reply.empty()) {
          bool longQuerySafeMode = result.value("longQuerySafeMode", false);
          int textTokens = roughTokenCount(text);
          std::string replyLower = reply;
          std::transform(replyLower.begin(), replyLower.end(),
                         replyLower.begin(),
                         [](unsigned char c) { return (char)std::tolower(c); });
          if (longQuerySafeMode || replyLower == "disconnected" ||
              text.size() >= 180 || textTokens >= 16)
            return;
          if (isLikelyGibberishReply(reply))
            return;
          if (containsInternalContextMarkers(reply) ||
              hasExcessUnknownTokens(reply))
            return;

          if (!dialogLearnGraphContext_) {
            graphContext.clear();
          } else {
            bool cleanedGraph = false;
            graphContext = sanitizeInputText(graphContext, cleanedGraph);
            if (containsInternalContextMarkers(graphContext))
              graphContext.clear();
            if (graphContext.size() > 512)
              graphContext.resize(512);
          }

          float verifyScore = 0.0f;
          if (result.contains("verify") && result["verify"].is_object()) {
            verifyScore = result["verify"].value("score", 0.0f);
          }
          float addonSignal = 0.0f;
          std::string feedbackSource = "implicit_dialog";
          if (result.contains("graph") && result["graph"].is_object()) {
            const auto &g = result["graph"];
            if (g.contains("addon") && g["addon"].is_object()) {
              addonSignal = 1.0f;
              std::string n =
                  g["addon"].value("name", g["addon"].value("addon", ""));
              std::string t = g["addon"].value("type", "");
              if (!n.empty())
                feedbackSource = "addon:" + n;
              else if (!t.empty())
                feedbackSource = "addonType:" + t;
            }
          }
          if (result.contains("sparkGnnStage2") &&
              result["sparkGnnStage2"].is_string()) {
            std::string s = result["sparkGnnStage2"].get<std::string>();
            if (!s.empty())
              addonSignal += 0.2f;
          }
          float addonScale = 0.35f;
          {
            std::lock_guard<std::mutex> lock(transformerMu_);
            addonScale = transformer_.params().value("addonRewardScale", 0.35f);
          }
          float reward = std::max(
              -1.0f, std::min(1.0f, verifyScore + addonScale * addonSignal));
          bool trainTick = dialogTransformerLearning_ && !longQuerySafeMode &&
                           (dialogCounters_.total % 6 == 0);
          transformer::TrainSample sample{text, reply, graphContext};
          if (dialogTransformerLearning_ && !longQuerySafeMode) {
            launchDialogTask([this, sample]() {
              try {
                std::unique_lock<std::mutex> lock(transformerMu_,
                                                  std::try_to_lock);
                if (!lock.owns_lock())
                  return;
                transformer_.jointTrain(
                    std::vector<transformer::TrainSample>{sample}, 1, 0.001f,
                    0.35f);
              } catch (...) {
              }
            });
          }
          if (dialogTransformerLearning_) {
            launchDialogTask([this, text, graphContext, reply, reward,
                              trainTick, feedbackSource]() {
              try {
                std::unique_lock<std::mutex> lock(transformerMu_,
                                                  std::try_to_lock);
                if (!lock.owns_lock())
                  return;
                transformer_.addPreferenceFeedback(text, graphContext, reply,
                                                   std::string(), reward,
                                                   feedbackSource);
                if (trainTick) {
                  transformer_.trainFromFeedback(1);
                }
              } catch (...) {
              }
            });
          }
        }
      } catch (...) {
      }

      const auto total = dialogCounters_.total;
      if (!rlDisabled_ &&
          (total - dialogCounters_.lastRL >= dialogThresholds_.rlEvery)) {
        dialogCounters_.lastRL = total;
        launchDialogTask([this]() {
          try {
            ensureRL()->learn(1);
          } catch (...) {
          }
        });
      }
      if (!advDisabled_ &&
          (total - dialogCounters_.lastADV >= dialogThresholds_.advEvery)) {
        dialogCounters_.lastADV = total;
        std::string text;
        if (payload.contains("text") && payload["text"].is_string()) {
          text = payload["text"].get<std::string>();
        } else if (payload.contains("tokens") && payload["tokens"].is_array()) {
          std::ostringstream oss;
          bool first = true;
          for (auto &t : payload["tokens"]) {
            if (!t.is_string())
              continue;
            if (!first)
              oss << " ";
            oss << t.get<std::string>();
            first = false;
          }
          text = oss.str();
        }
        auto trim = [](std::string s) {
          auto start = s.find_first_not_of(" \n\r\t");
          if (start == std::string::npos)
            return std::string();
          auto end = s.find_last_not_of(" \n\r\t");
          return s.substr(start, end - start + 1);
        };
        text = trim(text);
        std::vector<std::string> samples;
        if (!text.empty())
          samples.push_back(text);
        if (result.contains("reply") && result["reply"].is_string()) {
          samples.push_back(result["reply"].get<std::string>());
        }
        if (!samples.empty()) {
          launchDialogTask([this, samples]() {
            try {
              ensureADV()->attackAndDefend(samples);
            } catch (...) {
            }
          });
        }
      }

      if (!gnnGaDisabled_ &&
          (total - dialogCounters_.lastGNN >= dialogThresholds_.gnnEvery)) {
        dialogCounters_.lastGNN = total;
        std::vector<std::string> samples;
        std::string text = payload.value("text", payload.value("message", ""));
        if (!text.empty())
          samples.push_back(text);
        if (result.contains("reply") && result["reply"].is_string()) {
          std::string reply = result["reply"].get<std::string>();
          if (!reply.empty())
            samples.push_back(reply);
        }
        if (result.contains("graphContext") &&
            result["graphContext"].is_string()) {
          std::string gc = result["graphContext"].get<std::string>();
          if (dialogLearnGraphContext_ && !gc.empty() &&
              !containsInternalContextMarkers(gc))
            samples.push_back(gc);
        }
        launchDialogTask([this, samples]() {
          try {
            ensureGnnGa()->evolve(gnnGa_->generations(), gnnGa_->population(),
                                 samples, 0.35, 0.25, 0.30);
          } catch (...) {
          }
        });
      }
    } catch (...) {
    }
  }

  void
  respondJson(const std::function<void(const drogon::HttpResponsePtr &)> &cb,
              const json &j, drogon::HttpStatusCode code = drogon::k200OK) {
    try {
      if (logger_.enabled()) {
        int sc = (int)code;
        std::string payload;
        try {
          payload = j.dump();
        } catch (const std::exception &e) {
          payload = std::string("<json-dump-failed: ") + e.what() + ">";
        } catch (...) {
          payload = "<json-dump-failed: unknown>";
        }
        if (payload.size() > 2000)
          payload = payload.substr(0, 2000) + "...";
        if (sc >= 500) {
          logger_.log(LoggerCXX::Type::ERROR, std::string("http status=") +
                                                  std::to_string(sc) +
                                                  " payload=" + payload);
        } else if (sc >= 400) {
          logger_.log(LoggerCXX::Type::WARNING, std::string("http status=") +
                                                    std::to_string(sc) +
                                                    " payload=" + payload);
        }
      }

      auto resp = drogon::HttpResponse::newHttpJsonResponse(toJsoncpp(j));
      resp->setStatusCode(code);
      cb(resp);
      return;
    } catch (const std::exception &e) {
      if (logger_.enabled())
        logger_.log(LoggerCXX::Type::ERROR,
                    std::string("respondJson failed: ") + e.what());
      appendFatalLog(std::string("respondJson exception: ") + e.what());
    } catch (...) {
      if (logger_.enabled())
        logger_.log(LoggerCXX::Type::ERROR,
                    "respondJson failed: unknown exception");
      appendFatalLog("respondJson unknown exception");
    }

    try {
      Json::Value fallback;
      fallback["ok"] = false;
      fallback["error"] = "response-encode-failed";
      auto resp = drogon::HttpResponse::newHttpJsonResponse(fallback);
      resp->setStatusCode(drogon::k500InternalServerError);
      cb(resp);
      return;
    } catch (...) {
    }

    auto resp = drogon::HttpResponse::newHttpResponse();
    resp->setStatusCode(drogon::k500InternalServerError);
    resp->setContentTypeCode(drogon::CT_APPLICATION_JSON);
    resp->setBody("{\"ok\":false,\"error\":\"response-failed\"}");
    cb(resp);
  }

  void
  unauthorized(const std::function<void(const drogon::HttpResponsePtr &)> &cb) {
    if (hasAuthError_) {
      json payload{{"ok", false}, {"error", lastAuthError_.error}};
      if (!lastAuthError_.message.empty())
        payload["message"] = lastAuthError_.message;
      logSecurityEvent(std::string("unauthorized response error=") +
                       lastAuthError_.error);
      respondJson(cb, payload, lastAuthError_.code);
      return;
    }
    logSecurityEvent("unauthorized response error=unauthorized");
    respondJson(cb, json{{"ok", false}, {"error", "unauthorized"}},
                drogon::k401Unauthorized);
  }

  void
  badRequest(const std::function<void(const drogon::HttpResponsePtr &)> &cb,
             const std::string &msg) {
    if (logger_.enabled())
      logger_.log(LoggerCXX::Type::WARNING, std::string("bad request: ") + msg);
    respondJson(cb, json{{"ok", false}, {"error", msg}},
                drogon::k400BadRequest);
  }
};

#ifdef PHOENIX_RACE_SENTINEL
/* Phase-2 RaceSentinel: declared here because main's TU does not include
   addon.hpp directly; the definition lives in addon.cpp. */
namespace addon {
bool invokeAddonOnlineLookup(const nlohmann::json &input,
                             const nlohmann::json &options,
                             nlohmann::json &out);
}  // namespace addon
#endif

/* v8.3: out-of-line so GatewayServer's constructor lambda can call a prior
   declaration without a duplicate in-class definition (C++ forbids both). */
inline int GatewayServer::seedGnnGraphFromRobotsCorpus(int maxDocs,
                                                       const char *sourceTag) {
  if (maxDocs <= 0)
    return 0;
  static std::mutex gCorpusMu;
  std::lock_guard<std::mutex> corpusLock(gCorpusMu);
  auto rt = activeRuntime();
  auto st = rt ? std::dynamic_pointer_cast<RuntimeState>(rt) : nullptr;
  if (!st) {
    std::cout << "[corpus-pretrain] skip: no RuntimeState" << std::endl;
    return 0;
  }
  const std::string src = sourceTag ? sourceTag : "gnn-pretrain";
  const std::string stampPath = phoenix::resolveConfig<std::string>(
      "mission.corpusPretrainStamp",
      std::string("./runtime_store/corpus_pretrain_stamp.json"));

  /* The stamp is the dedupe ledger:
       file / fingerprint  -> which corpus file + content revision the cursor
                              belongs to (a change triggers a re-scan)
       cursor              -> next collect() offset in that file
       eof                 -> this file was consumed to its end
       unit_keys[]         -> content keys already persisted (bounded FIFO;
                              survives a cursor reset so a re-scan cannot
                              duplicate history rows)
       ingested_total      -> cumulative unique units (legacy "ingested") */
  nlohmann::json stamp = nlohmann::json::object();
  try {
    std::ifstream in(stampPath);
    if (in)
      in >> stamp;
  } catch (...) {
    stamp = nlohmann::json::object();
  }
  if (!stamp.is_object())
    stamp = nlohmann::json::object();

  auto writeStamp = [&]() {
    try {
      std::filesystem::create_directories(
          std::filesystem::path(stampPath).parent_path());
      std::ofstream out(stampPath);
      out << stamp.dump(2);
    } catch (...) {
    }
  };

  /* Fast path: the corpus already has this many unique units recorded AND the
     recorded file revision is unchanged.  The fingerprint check is essential:
     without it a corpus already at >= maxDocs would ignore units appended
     later (the exact "no data loss for new units" requirement). */
  const int priorTotal =
      stamp.value("ingested_total", stamp.value("ingested", 0));
  if (priorTotal >= maxDocs && stamp.value("eof", true)) {
    bool corpusUnchanged = false;
    const std::string stampFileFast = stamp.value("file", std::string());
    const std::string stampFpFast = stamp.value("fingerprint", std::string());
    if (!stampFileFast.empty() && !stampFpFast.empty()) {
      try {
        phoenix::corpus::CorpusFileStamp fs;
        fs.name = stampFileFast;
        std::error_code ec;
        fs.size = fs::file_size(st->config().robotsDir / stampFileFast, ec);
        if (!ec) {
          const auto mt =
              fs::last_write_time(st->config().robotsDir / stampFileFast, ec);
          if (!ec) {
            fs.mtimeMs =
                std::chrono::duration_cast<std::chrono::milliseconds>(
                    mt.time_since_epoch())
                    .count();
            corpusUnchanged =
                phoenix::corpus::corpusFingerprint({fs}) == stampFpFast;
          }
        }
      } catch (...) {
      }
    }
    if (corpusUnchanged) {
      static std::atomic<bool> loggedDone{false};
      if (!loggedDone.exchange(true))
        std::cout << "[corpus-pretrain] skip: stamp already has >= " << maxDocs
                  << " unique units (" << stampPath << ")" << std::endl;
      return 0;
    }
  }

  /* The old code tried wikitext-103-all / wikitext-101-all / wikitext-103-rdk
     and then any robots/*.txt.  Keep that priority order, but pick the file
     up front so the cursor is unambiguous. */
  const std::vector<std::string> robotsFiles = st->listRobotsFiles();
  const std::vector<std::string> kPriority = {
      "wikitext-103-all.txt", "wikitext-101-all.txt", "wikitext-103-rdk.txt"};
  const fs::path robotsDir = st->config().robotsDir;
  auto fileUsable = [&](const std::string &name) {
    if (name.empty())
      return false;
    if (std::find(robotsFiles.begin(), robotsFiles.end(), name) ==
        robotsFiles.end())
      return false;
    std::error_code ec;
    const auto sz = fs::file_size(robotsDir / name, ec);
    return !ec && sz > 0;
  };
  std::string srcFile;
  for (const auto &name : kPriority) {
    if (fileUsable(name)) {
      srcFile = name;
      break;
    }
  }
  if (srcFile.empty()) {
    for (const auto &name : robotsFiles) {
      if (fileUsable(name)) {
        srcFile = name;
        break;
      }
    }
  }
  if (srcFile.empty()) {
    std::cout << "[corpus-pretrain] skip: no robots/wikitext units "
              << "(looked for wikitext-103-all.txt / wikitext-101-all.txt / "
                 "robots/*.txt) source="
              << src << std::endl;
    return 0;
  }

  phoenix::corpus::CorpusFileStamp fstamp;
  fstamp.name = srcFile;
  try {
    std::error_code ec;
    fstamp.size = fs::file_size(robotsDir / srcFile, ec);
    if (ec)
      fstamp.size = 0;
    const auto mt = fs::last_write_time(robotsDir / srcFile, ec);
    if (!ec) {
      fstamp.mtimeMs = std::chrono::duration_cast<std::chrono::milliseconds>(
                           mt.time_since_epoch())
                           .count();
    }
  } catch (...) {
  }
  const std::string fingerprint =
      phoenix::corpus::corpusFingerprint({fstamp});
  const std::string stampFp = stamp.value("fingerprint", std::string());
  const std::string stampFile = stamp.value("file", std::string());
  const bool hasUnitKeys = stamp.contains("unit_keys");
  int cursor = stamp.value("cursor", 0);
  bool corpusEof = stamp.value("eof", false);
  if (!stampFp.empty() && (stampFp != fingerprint || stampFile != srcFile)) {
    /* Corpus content changed: re-scan from the top; unit_keys still filters
       everything already persisted. */
    cursor = 0;
    corpusEof = false;
  } else if (stampFp.empty() && !hasUnitKeys) {
    /* Migration from the pre-dedupe stamp: it recorded how many units had
       been walked but not where.  Start after that prefix. */
    cursor = std::max(0, stamp.value("ingested", 0));
    corpusEof = false;
  }
  if (corpusEof) {
    static std::atomic<bool> loggedEof{false};
    if (!loggedEof.exchange(true))
      std::cout << "[corpus-pretrain] skip: corpus already fully ingested ("
                << "file=" << srcFile
                << " units_unique=" << stamp.value("ingested_total", 0)
                << " dup_skipped=" << stamp.value("units_dup_total", 0)
                << ")" << std::endl;
    return 0;
  }

  auto docs = st->collectRobotsDocuments(nlohmann::json{
      {"limit", maxDocs},
      {"offset", cursor},
      {"shuffle", false},
      {"files", nlohmann::json::array({srcFile})}});
  if (docs.empty()) {
    stamp["file"] = srcFile;
    stamp["fingerprint"] = fingerprint;
    stamp["cursor"] = 0;
    stamp["eof"] = true;
    stamp["ingested"] = stamp.value("ingested_total", 0);
    stamp["ingested_last"] = 0;
    writeStamp();
    static std::atomic<bool> loggedNoNew{false};
    if (!loggedNoNew.exchange(true))
      std::cout << "[corpus-pretrain] skip: no new units at cursor=" << cursor
                << " file=" << srcFile
                << " units_unique=" << stamp.value("ingested_total", 0)
                << " source=" << src << std::endl;
    return 0;
  }

  std::vector<std::string> pageKeys;
  pageKeys.reserve(docs.size());
  for (const auto &d : docs)
    pageKeys.push_back(phoenix::corpus::unitKey(d.file, d.text));
  const auto plan =
      phoenix::corpus::planCorpusPage(stamp, pageKeys, cursor, maxDocs);

  const int nodeN = static_cast<int>(st->graph().nodeCount());
  int ingested = 0;
  int memN = 0;
  int emoN = 0;
  int inPageDup = 0;
  const std::string ccmPath = phoenix::instance::ccmStorePath();
  std::unordered_set<std::string> pageSeen;
  for (size_t pageIdx : plan.ingest) {
    auto &d = docs[pageIdx];
    if (d.text.empty())
      continue;
    /* Two units with the same content in one page: the pre-loop stamp cannot
       know about the first one yet, so filter here as well. */
    if (!pageSeen.insert(pageKeys[pageIdx]).second) {
      ++inPageDup;
      continue;
    }
    st->ingestDocument(
        nlohmann::json{{"text", d.text}, {"source", src + ":" + srcFile}});
    if (memN < 48) {
      try {
        phoenix::memory::ccmRemember(ccmPath, "corpus:" + srcFile, d.text);
        cognitionMemory_.put("corpus:" + srcFile + ":" + std::to_string(memN),
                             nlohmann::json{{"text", d.text},
                                            {"file", srcFile},
                                            {"source", src}},
                             0.35);
      } catch (...) {
      }
      ++memN;
    }
    if (emotionSystem_) {
      try {
        /* v10.1 PAD: the corpus channel also feeds the instinct appraisal as
           the stimulus.  The novelty signal is ingested BEFORE evaluation so
           the tensor reflects this unit's pre-processing, not the previous
           tick's.  One history row per genuinely new unit. */
        cognitionManager_.ingestSensation(nlohmann::json{
            {"type", "novelty"},
            {"intensity", 0.35},
            {"valence", 0.0},
            {"source", "corpus:" + srcFile},
            {"contextTag", "corpus"}});
        const auto emoEval = cognitionManager_.evaluateInstinctsFor("corpus");
        const phoenix::emotion::EmotionTensor corpusStimulus =
            phoenix::emotion::EmotionTensor::fromJson(
                emoEval.value("result", nlohmann::json::object())
                    .value("emotionTensor", nlohmann::json::object()));
        emotionSystem_->processMessage(
            "corpus:" + srcFile, d.text, emoN, &corpusStimulus,
            phoenix::emotion::EmotionSampleMeta{"corpus"});
      } catch (...) {
      }
      ++emoN;
    }
    phoenix::corpus::stampRememberUnitKey(stamp, pageKeys[pageIdx]);
    ++ingested;
  }

  const int dupSkipped = static_cast<int>(plan.duplicates) + inPageDup;
  const int newTotal =
      stamp.value("ingested_total", stamp.value("ingested", 0)) + ingested;
  stamp["file"] = srcFile;
  stamp["fingerprint"] = fingerprint;
  stamp["ingested_total"] = newTotal;
  stamp["ingested"] = newTotal; /* legacy readers */
  stamp["ingested_last"] = ingested;
  stamp["units_dup_total"] =
      stamp.value("units_dup_total", 0) + dupSkipped;
  stamp["cursor"] = plan.endOfCorpus ? 0 : plan.nextCursor;
  stamp["eof"] = plan.endOfCorpus;
  stamp["nodesWas"] = nodeN;
  stamp["memory"] = memN;
  stamp["emotion"] = emoN;
  stamp["source"] = src;
  writeStamp();
  std::cout << "[corpus-pretrain] file=" << srcFile
            << " page=" << docs.size() << " units_new=" << ingested
            << " units_dup=" << dupSkipped
            << " cursor=" << (plan.endOfCorpus ? 0 : plan.nextCursor)
            << " eof=" << (plan.endOfCorpus ? 1 : 0)
            << " units_unique=" << newTotal << " nodes_was=" << nodeN
            << " memory=" << memN << " emotion=" << emoN
            << " source=" << src << std::endl;
  return ingested;
}

/* A5-only seed-text filter: instruction/filler words (and the common 1200-word
   length token) otherwise dominate the text-meme lattice (e.g. "briefing"
   outranks "Byzantine"/"theme").  This is only used to build the A5 outline
   FrameMemeSet; the general producer and A4 rows keep the full goal text. */
static std::string a5OutlineSeedText(const std::string &goal) {
  static const std::unordered_set<std::string> stop = {
      "a", "an", "the", "of", "on", "in", "to", "for", "with", "and", "or",
      "its", "as", "at", "by", "from", "this", "that", "these", "those",
      "into", "about", "how", "works", "worked", "write", "explain",
      "describe", "summarise", "summarize", "review", "tutorial", "briefing",
      "structured", "guide", "sections", "section", "examples", "example",
      "sources", "history", "cases", "case", "caveats", "steps", "step",
      "headings", "heading", "derivation", "short", "concrete", "three",
      "list", "words", "word", "using"};
  std::string out;
  std::string tok;
  auto flush = [&]() {
    if (tok.empty())
      return;
    const bool numeric = std::all_of(tok.begin(), tok.end(), [](unsigned char ch) {
      return std::isdigit(ch) != 0;
    });
    if (!stop.count(tok) && !(numeric && (tok.size() <= 2 || tok == "1200"))) {
      if (!out.empty())
        out.push_back(' ');
      out += tok;
    }
    tok.clear();
  };
  for (unsigned char ch : goal) {
    if (std::isalnum(ch))
      tok.push_back(static_cast<char>(std::tolower(ch)));
    else
      flush();
  }
  flush();
  return out;
}

inline std::string GatewayServer::buildMissionOutline(const std::string &goal) {
  {
    std::lock_guard<std::mutex> lock(outlineMu_);
#ifdef PHOENIX_RACE_SENTINEL
    race_sentinel::ShadowZone rs_zone_outline(
        "GatewayServer::missionOutlineCache_");
#endif
    auto it = missionOutlineCache_.find(goal);
    if (it != missionOutlineCache_.end())
      return it->second;
  }
  std::string outline;
  try {
    auto runtime = activeRuntime();
    auto rtState =
        runtime ? std::dynamic_pointer_cast<RuntimeState>(runtime) : nullptr;
    if (rtState) {
      nlohmann::json snap = rtState->graph().exportSnapshot();
      bool outlineTaskScope = false;
      std::unordered_map<std::string, std::vector<std::string>> outlineNodeWords;
      std::unordered_map<std::string, std::vector<std::string>> outlineWordNodes;
      const std::string outlineGraphSnapshot =
          phoenix::cfgOr<std::string>("mission.outlineGraphSnapshot", "");
      if (!outlineGraphSnapshot.empty()) {
        std::ifstream in(outlineGraphSnapshot);
        if (in) {
          nlohmann::json scoped;
          try {
            in >> scoped;
          } catch (...) {
            scoped = nlohmann::json();
          }
          if (scoped.is_object() && scoped.contains("nodes") &&
              scoped["nodes"].is_array() && !scoped["nodes"].empty()) {
            snap = std::move(scoped);
            try {
              if (snap.contains("node_words") && snap["node_words"].is_object()) {
                for (auto &kv : snap["node_words"].items()) {
                  std::vector<std::string> ws;
                  if (kv.value().is_array()) {
                    for (auto &w : kv.value())
                      if (w.is_string()) ws.push_back(w.get<std::string>());
                  }
                  if (ws.empty()) continue;
                  outlineNodeWords[kv.key()] = ws;
                  for (const auto &w : ws) outlineWordNodes[w].push_back(kv.key());
                }
                outlineTaskScope = !outlineNodeWords.empty();
              }
            } catch (...) {
              outlineTaskScope = false;
            }
            if (config_.httpLog)
              std::cout << "[outline-scope] task graph snapshot="
                        << outlineGraphSnapshot
                        << " nodes=" << snap["nodes"].size()
                        << " word_nodes=" << outlineWordNodes.size() << std::endl;
          }
        }
      }
      auto outlineMemeWords = [&](const std::string &id) -> std::vector<std::string> {
        if (outlineTaskScope) {
          auto it = outlineNodeWords.find(id);
          return it == outlineNodeWords.end() ? std::vector<std::string>{}
                                              : it->second;
        }
        return rtState ? rtState->getMemeWords(id) : std::vector<std::string>{};
      };
      auto outlineWordMemes = [&](const std::string &w) -> std::vector<std::string> {
        if (outlineTaskScope) {
          auto it = outlineWordNodes.find(w);
          return it == outlineWordNodes.end() ? std::vector<std::string>{}
                                              : it->second;
        }
        return rtState ? rtState->getWordMemeSetPublic(w)
                       : std::vector<std::string>{};
      };
      struct OS {
        std::string id;
        double score;
      };
      std::vector<OS> scored;
      std::unordered_map<std::string, std::vector<std::string>> nb;
      if (snap.contains("nodes") && snap["nodes"].is_array()) {
        for (auto &n : snap["nodes"]) {
          std::string id = n.value("id", std::string());
          if (id.empty())
            continue;
          double wsum = 0.0;
          std::vector<std::string> nbs;
          for (auto &e : n.value("neighbors", nlohmann::json::array())) {
            wsum += e.value("weight", 0.0);
            std::string to = e.value("to", std::string());
            if (!to.empty())
              nbs.push_back(to);
          }
          /* Specificity, not degree. A hub's edge mass is spread across
             many neighbors, so it must not open the outline walk.
             wsum/(1+degree) is the same idea as the typical-set cut:
             hub spray stays out of the seed. */
          scored.push_back(
              {id, wsum / (1.0 + static_cast<double>(nbs.size()))});
          nb[id] = std::move(nbs);
        }
      }
      std::sort(scored.begin(), scored.end(),
                [](const OS &a, const OS &b) { return a.score > b.score; });
      /* Goal-term seeding.  The previous version rescored only the top 24
         specificity hubs and required two goal words to co-occur in one
         meme, so goal terms spread across nodes (and terms below the top 24)
         never seeded the walk.  Resolve every non-instruction goal token
         against the KVM word->meme index and rank those memes first; fall
         back to specificity when the graph has no goal vocabulary. */
      std::unordered_map<std::string, double> goalHit;
      std::unordered_map<std::string, double> goalTokenWeight;
      std::unordered_map<std::string, int> goalTokenCount;
      std::unordered_map<std::string, double> goalInfo;
      std::unordered_map<std::string, std::vector<std::string>> goalInfoWords;
      std::unordered_set<std::string> goalTokens;
      const int minGoalTokens =
          std::max(1, phoenix::cfgOr<int>("mission.outlineMinGoalTokens", 1));
      const bool useSubtopicKeywords =
          phoenix::cfgOr<bool>("mission.outlineSubtopicKeywords", false);
      const double outlineUtilityWeight =
          phoenix::cfgOr<double>("mission.outlineUtilityWeight", 0.0);
      const int outlineSubtopicSlots = std::max(
          0, std::min(5, phoenix::cfgOr<int>("mission.outlineSubtopicSlots", 0)));
      const int outlineKeywordLimit = std::max(
          3, std::min(6, phoenix::cfgOr<int>("mission.outlineKeywordLimit", 3)));
      std::unordered_map<std::string, double> neighborInfo;
      std::unordered_map<std::string, std::vector<std::string>> neighborInfoWords;
      std::vector<std::pair<double, std::string>> neighborOrder;
      const bool useSubtopicNeighbors =
          phoenix::cfgOr<bool>("mission.outlineSubtopicNeighbors", false);
      const int neighborSlots = std::max(
          0, std::min(4, phoenix::cfgOr<int>(
                             "mission.outlineSubtopicNeighborSlots", 0)));
      if (!goal.empty() && !scored.empty() && rtState) {
        static const std::unordered_set<std::string> goalStop{
            "a", "an", "the", "and", "or", "with", "for", "to", "of", "in",
            "on", "how", "what", "is", "are", "its", "as", "by", "from",
            "at", "we", "you", "i", "short", "three", "concrete",
            "structured", "examples", "word", "words", "write", "explain",
            "describe", "summarise", "review", "list", "steps", "sources",
            "caveats", "sections", "headings", "works", "work", "brief"};
        std::unordered_set<std::string> seenGoal;
        const bool useIdf =
            phoenix::cfgOr<bool>("mission.outlineIdf", false);
        const int maxGoalTokenDf =
            phoenix::cfgOr<int>("mission.outlineMaxGoalTokenDf", 0);
        auto addGoalToken = [&](const std::string &tok) {
          if (tok.size() < 2 || goalStop.count(tok) ||
              !seenGoal.insert(tok).second)
            return;
          auto memes = outlineWordMemes(tok);
          if (memes.empty())
            return;
          if (maxGoalTokenDf > 0 &&
              static_cast<int>(memes.size()) > maxGoalTokenDf)
            return;
          const double df = std::max(1.0, static_cast<double>(memes.size()));
          const double w = useIdf ? 1.0 / std::sqrt(df) : 1.0;
          goalTokenWeight[tok] = w;
          goalTokens.insert(tok);
        };
        for (const auto &tok : phoenix::memetic::orderedMemeTokens(goal))
          addGoalToken(tok);
        /* tokenize keeps hyphenated words (e.g. dunning-kruger) that the
           ordered tokenizer splits; the graph word index stores the hyphen. */
        for (const auto &tok : tokenize(goal))
          addGoalToken(tok);
        const double minGoalWeightRatio =
            phoenix::cfgOr<double>("mission.outlineMinGoalWeightRatio", 0.0);
        double maxGoalWeight = 0.0;
        for (const auto &tok : goalTokens)
          maxGoalWeight = std::max(maxGoalWeight, goalTokenWeight[tok]);
        for (const auto &tok : goalTokens) {
          const double w = goalTokenWeight[tok];
          if (minGoalWeightRatio > 0.0 &&
              w + 1e-12 < minGoalWeightRatio * maxGoalWeight)
            continue;
          auto memes = outlineWordMemes(tok);
          for (const auto &id : memes) {
            goalHit[id] += w;
            goalTokenCount[id] += 1;
          }
        }
        if (useSubtopicKeywords && !goalHit.empty()) {
          static const std::unordered_set<std::string> infoStop{
              "during", "works", "work", "using", "used", "use", "also",
              "such", "than", "then", "there", "these", "those", "each",
              "every", "both", "between", "through", "before", "after",
              "above", "below", "out", "off", "up", "down", "more", "most",
              "some", "any", "all", "other", "only", "same", "very", "can",
              "may", "should", "would", "could", "will", "shall", "must",
              "does", "do", "did", "has", "have", "had", "being", "been",
              "was", "were", "are", "is", "be", "by", "for", "from", "with",
              "without", "into", "onto", "over", "under", "about", "against",
              "among", "within", "across", "around", "while", "when", "where",
              "which", "who", "whom", "whose", "why", "how", "what", "that",
              "this", "it", "its", "they", "their", "them", "we", "us", "our",
              "you", "your", "i", "me", "my", "he", "she", "his", "her",
              "him", "not", "no", "yes", "if", "else", "because", "although",
              "though", "however", "therefore", "thus", "too", "just", "one",
              "two", "three", "four", "five", "six", "seven", "eight", "nine",
              "ten", "first", "second", "third", "next", "last", "new", "old",
              "many", "much", "few", "less", "least", "own", "so", "here",
              "include", "includes", "included", "including", "defines",
              "define", "defined", "specifies", "specified", "establishes",
              "establish", "reduces", "reduce", "compared", "compare",
              "earlier", "combines", "combine", "shows", "show", "shown",
              "discusses", "discuss", "reviewed", "review", "studied", "study",
              "studies", "research", "results", "result", "evidence",
              "outcomes", "outcome", "patterns", "pattern", "attempts",
              "attempt", "reproduce", "reproduces", "examines", "examine",
              "documents", "document", "mixed", "sits", "grows", "grow",
              "shrinks", "shrink", "responds", "respond", "competing",
              "compete", "influenced", "influence", "evolution", "part",
              "technology", "technologies", "data", "sender",
              "acknowledgments", "acknowledgements", "phases", "fair", "uses",
              "using", "used", "follow", "following"};
          const bool useCooccur =
              phoenix::cfgOr<bool>("mission.outlineSubtopicCooccur", false);
          std::unordered_map<std::string, int> goalWordFreq;
          if (useCooccur) {
            for (const auto &kv : goalHit) {
              auto ws = outlineMemeWords(kv.first);
              std::unordered_set<std::string> uniq;
              for (const auto &w : ws) {
                if (goalTokens.count(w) || w.size() < 2 ||
                    goalStop.count(w) || infoStop.count(w))
                  continue;
                uniq.insert(w);
              }
              for (const auto &w : uniq)
                goalWordFreq[w]++;
            }
          }
          auto wordIdf = [&](const std::string &w) -> double {
            if (w.size() < 2 || goalStop.count(w) || infoStop.count(w))
              return 0.0;
            auto memes = outlineWordMemes(w);
            const double df =
                std::max(1.0, static_cast<double>(memes.size()));
            const double idf = 1.0 / std::sqrt(df);
            if (useCooccur) {
              const int co = goalWordFreq.count(w) ? goalWordFreq.at(w) : 0;
              return idf * (1.0 + std::log(1.0 + static_cast<double>(co)));
            }
            return idf;
          };
          for (const auto &kv : goalHit) {
            auto ws = outlineMemeWords(kv.first);
            std::vector<std::pair<double, std::string>> words;
            for (const auto &w : ws) {
              if (goalTokens.count(w))
                continue;
              const double iw = wordIdf(w);
              if (iw > 0.0)
                words.push_back({iw, w});
            }
            std::stable_sort(words.begin(), words.end(),
                             [](const auto &a, const auto &b) {
                               return a.first > b.first;
                             });
            double info = 0.0;
            std::vector<std::string> top;
            for (size_t i = 0; i < words.size(); ++i) {
              info += words[i].first;
              if (i < 6)
                top.push_back(words[i].second);
            }
            goalInfo[kv.first] = info;
            goalInfoWords[kv.first] = std::move(top);
          }
          if (useSubtopicNeighbors) {
            std::unordered_set<std::string> nset;
            for (const auto &kv : goalHit) {
              auto it = nb.find(kv.first);
              if (it == nb.end())
                continue;
              for (const auto &nx : it->second)
                if (!goalHit.count(nx))
                  nset.insert(nx);
            }
            for (const auto &nid : nset) {
              auto ws = outlineMemeWords(nid);
              std::vector<std::pair<double, std::string>> words;
              for (const auto &w : ws) {
                if (goalTokens.count(w))
                  continue;
                const double iw = wordIdf(w);
                if (iw > 0.0)
                  words.push_back({iw, w});
              }
              std::stable_sort(words.begin(), words.end(),
                               [](const auto &a, const auto &b) {
                                 return a.first > b.first;
                               });
              double info = 0.0;
              std::vector<std::string> top;
              for (size_t i = 0; i < words.size(); ++i) {
                info += words[i].first;
                if (i < 6)
                  top.push_back(words[i].second);
              }
              neighborInfo[nid] = info;
              neighborInfoWords[nid] = std::move(top);
              neighborOrder.push_back({info, nid});
            }
            std::stable_sort(neighborOrder.begin(), neighborOrder.end(),
                             [](const auto &a, const auto &b) {
                               return a.first > b.first;
                             });
          }
        }
        if (!goalHit.empty()) {
          std::stable_sort(scored.begin(), scored.end(),
                           [&](const OS &a, const OS &b) {
                             const int ca = goalTokenCount.count(a.id)
                                                ? goalTokenCount.at(a.id)
                                                : 0;
                             const int cb = goalTokenCount.count(b.id)
                                                ? goalTokenCount.at(b.id)
                                                : 0;
                             if (minGoalTokens > 1 && ca != cb)
                               return ca > cb;
                             const double ga =
                                 goalHit.count(a.id) ? goalHit.at(a.id) : 0.0;
                             const double gb =
                                 goalHit.count(b.id) ? goalHit.at(b.id) : 0.0;
                             if (useSubtopicKeywords &&
                                 outlineUtilityWeight > 0.0) {
                               const double ia = goalInfo.count(a.id)
                                                     ? goalInfo.at(a.id)
                                                     : 0.0;
                               const double ib = goalInfo.count(b.id)
                                                     ? goalInfo.at(b.id)
                                                     : 0.0;
                               const double sa = ga + outlineUtilityWeight * ia;
                               const double sb = gb + outlineUtilityWeight * ib;
                               if (sa != sb)
                                 return sa > sb;
                             }
                             if (ga != gb)
                               return ga > gb;
                             return a.score > b.score;
                           });
        }
      }
      /* A5 (v10.1 io-decomp) product caller: when the meme producer is on and
         io.decomp.graphWindow is on, build the outline window from the goal's
         FrameMemeSet via MemeGraph::buildWindow(FrameMemeSet, ...).  The
         window is a candidate set: rank it by the same specificity + goal-word
         signal as the legacy outline instead of taking the raw window prefix.
         Flag-off / empty sets stay byte-identical to the old walk.  graphWindow
         is independent of io.decomp.enabled so A4 rows stay parked. */
      std::vector<std::string> memeWindowIds;
      std::vector<std::string> memeSeedIds;
      try {
        const auto &ioCfg = ioDecompConfig();
        if (!goal.empty() && ioCfg.graphWindow &&
            phoenix::memetic::memeProducerService().enabled()) {
          phoenix::multimodal::SemanticUnit goalUnit;
          goalUnit.modality = phoenix::multimodal::Modality::Text;
          const std::string seedText = a5OutlineSeedText(goal);
          goalUnit.content = seedText.empty() ? goal : seedText;
          if (enrichUnitWithMemeSet(goalUnit)) {
            const std::size_t maxSeedIds = static_cast<std::size_t>(
                std::max(1, std::min(24, phoenix::cfgOr<int>("mission.outlineSize", 12))));
            auto seeds = phoenix::memetic::memeSetGraphWindow(
                goalUnit.memeSet, ioCfg.minWeight, maxSeedIds);
            if (!seeds.empty()) {
              memeSeedIds = seeds;
              auto mwin = rtState->graph().buildWindow(
                  goalUnit.memeSet, std::vector<std::string>{}, ioCfg.graphWindow,
                  ioCfg.graphRadius, ioCfg.minWeight, maxSeedIds);
              memeWindowIds = std::move(mwin.ids);
              std::cout << "[io-decomp] outline graph-window from memeSet seeds="
                        << seeds.size() << " window=" << memeWindowIds.size()
                        << std::endl;
            }
          }
        }
      } catch (...) {
        memeWindowIds.clear(); /* A5 is fail-open; legacy outline still runs */
        memeSeedIds.clear();
      }
      /* A5 candidate ranking: the A5 window can contain nodes beyond the
         8,192-node exportSnapshot subset, so do not filter it by snapshotIds
         (that discarded the highest-weight goal seeds).  Keep all window ids,
         put the high-weight goal seeds first, then rank the remaining window
         nodes by node specificity and apply the same goal-word lift to the
         top 24 of that non-seed list. */
      std::vector<std::string> memeWindowRanked;
      if (!memeWindowIds.empty()) {
        std::unordered_set<std::string> windowAllowed(memeWindowIds.begin(),
                                                      memeWindowIds.end());
        const auto filteredWindow = phoenix::memetic::mergeMemeWindowOrder(
            memeWindowIds, std::vector<std::string>{}, windowAllowed);
        std::unordered_map<std::string, double> specificity;
        specificity.reserve(scored.size());
        for (const auto &s : scored)
          specificity[s.id] = s.score;

        std::unordered_set<std::string> seedSet(memeSeedIds.begin(),
                                                memeSeedIds.end());
        std::vector<std::string> seedRanked;
        std::unordered_set<std::string> seenSeed;
        for (const auto &id : memeSeedIds) {
          if (!id.empty() && windowAllowed.count(id) &&
              seenSeed.insert(id).second)
            seedRanked.push_back(id);
        }
        std::vector<std::string> nonSeedWindow;
        for (const auto &id : filteredWindow)
          if (!seedSet.count(id))
            nonSeedWindow.push_back(id);

        std::stable_sort(
            nonSeedWindow.begin(), nonSeedWindow.end(),
            [&](const std::string &a, const std::string &b) {
              const double sa = specificity.count(a) ? specificity.at(a) : 0.0;
              const double sb = specificity.count(b) ? specificity.at(b) : 0.0;
              if (std::abs(sa - sb) > 1e-12)
                return sa > sb;
              return a < b;
            });
        if (!goal.empty() && nonSeedWindow.size() > 1 && runtime) {
          const size_t cap = std::min<size_t>(nonSeedWindow.size(), 24);
          std::vector<phoenix::memetic::OrderedMeme> memes;
          memes.reserve(cap);
          for (size_t i = 0; i < cap; ++i) {
            auto ws = runtime->getMemeWords(nonSeedWindow[i]);
            std::string text;
            int kc = 0;
            for (auto &w : ws) {
              if (w.empty())
                continue;
              text += w;
              text.push_back(' ');
              if (++kc >= 8)
                break;
            }
            if (!text.empty())
              memes.push_back(phoenix::memetic::OrderedMeme{nonSeedWindow[i], text});
          }
          std::unordered_map<std::string, double> boost;
          for (const auto &s : phoenix::memetic::scoreOrderedMemes(goal, memes)) {
            if (s.present)
              boost[s.id] = s.mass * s.orderLift;
          }
          if (!boost.empty()) {
            std::stable_sort(
                nonSeedWindow.begin(),
                nonSeedWindow.begin() + static_cast<std::ptrdiff_t>(cap),
                [&](const std::string &a, const std::string &b) {
                  const double ba = boost.count(a) ? boost.at(a) : 0.0;
                  const double bb = boost.count(b) ? boost.at(b) : 0.0;
                  return ba > bb;
                });
          }
        }
        memeWindowRanked = std::move(seedRanked);
        memeWindowRanked.insert(memeWindowRanked.end(), nonSeedWindow.begin(),
                                nonSeedWindow.end());
      }
      std::unordered_set<std::string> seen;
      std::vector<std::string> ordered;
      const int outlineSizeCfg =
          std::max(4, std::min(24, phoenix::cfgOr<int>("mission.outlineSize", 12)));
      const int neighborTake =
          (useSubtopicNeighbors && !neighborOrder.empty())
              ? std::min<int>(neighborSlots, neighborOrder.size())
              : 0;
      const int goalCap = std::max(0, outlineSizeCfg - neighborTake);
      const bool goalFirst =
          phoenix::cfgOr<bool>("mission.outlineGoalFirst", false) &&
          !goalHit.empty();
      /* A5: ranked memetic-window nodes first, then the legacy order. */
      for (const auto &id : memeWindowRanked)
        if (seen.insert(id).second) ordered.push_back(id);
      if (goalFirst) {
        /* Goal-specific memes directly; the old outline walk expanded the
           first hit's neighbours and buried the other goal seeds. */
        for (const auto &s : scored) {
          if (!goalHit.count(s.id))
            continue;
          const int goalCount = goalTokenCount.count(s.id)
                                    ? goalTokenCount.at(s.id)
                                    : 0;
          if (goalCount < minGoalTokens)
            continue;
          if (seen.insert(s.id).second)
            ordered.push_back(s.id);
          if (ordered.size() >= static_cast<size_t>(goalCap))
            break;
        }
      }
      if (neighborTake > 0) {
        int added = 0;
        for (const auto &p : neighborOrder) {
          if (added >= neighborTake ||
              ordered.size() >= static_cast<size_t>(outlineSizeCfg))
            break;
          if (seen.insert(p.second).second) {
            ordered.push_back(p.second);
            ++added;
          }
        }
      }
      for (const auto &s : scored) {
        if (seen.count(s.id))
          continue;
        std::vector<std::string> queue{s.id};
        seen.insert(s.id);
        size_t qi = 0;
        while (qi < queue.size() &&
               ordered.size() < static_cast<size_t>(outlineSizeCfg)) {
          const std::string cur = queue[qi++];
          ordered.push_back(cur);
          auto it = nb.find(cur);
          if (it == nb.end())
            continue;
          for (const auto &nx : it->second) {
            if (!seen.count(nx)) {
              seen.insert(nx);
              queue.push_back(nx);
            }
          }
        }
      }
      int outlineSize = phoenix::cfgOr<int>("mission.outlineSize", 12);
      outlineSize = std::max(4, std::min(24, outlineSize));
      std::ostringstream oss;
      oss << "[OUTLINE - stable key-meme skeleton from long-term memory]\n";
      int cnt = 0;
      /* A5 outline quality guard: graph node word lists can contain English
         function words ("from", "the", "once").  They are useless as section
         headings and inflated the A5-ON stopword rate (82/288 items) in the
         delivered-outline A/B.  Keep the filter local to outline rendering;
         it changes no retrieval/ranking path. */
      auto outlineWordAllowed = [](const std::string &w) {
        if (w.size() < 2) return false;
        std::string l;
        l.reserve(w.size());
        for (unsigned char c : w)
          l.push_back(static_cast<char>(std::tolower(c)));
        static const std::unordered_set<std::string> stop = {
            "a", "an", "and", "are", "as", "at", "be", "but", "by", "can",
            "could", "did", "do", "does", "for", "from", "had", "has", "have",
            "he", "her", "here", "him", "his", "how", "i", "if", "in", "into",
            "is", "it", "its", "just", "may", "me", "might", "more", "most",
            "my", "no", "not", "of", "on", "once", "only", "or", "other", "our",
            "out", "over", "she", "should", "so", "some", "such", "than", "that",
            "the", "their", "them", "then", "there", "these", "they", "this",
            "those", "to", "up", "us", "very", "was", "we", "were", "what",
            "when", "where", "which", "who", "why", "will", "with", "would",
            "you", "your"};
        return !stop.count(l);
      };
      for (const auto &id : ordered) {
        if (cnt >= outlineSize)
          break;
        auto ws = outlineMemeWords(id);
        std::vector<std::string> orderedWords;
        const bool prioritizeWords =
            phoenix::cfgOr<bool>("mission.outlineGoalKeywords", false) &&
            goalHit.count(id);
        if (useSubtopicKeywords &&
            (goalHit.count(id) || neighborInfoWords.count(id))) {
          std::vector<std::pair<double, std::string>> goalWords;
          for (const auto &w : ws) {
            if (!goalTokens.count(w))
              continue;
            const double weight = goalTokenWeight.count(w)
                                      ? goalTokenWeight.at(w)
                                      : 1.0;
            goalWords.push_back({weight, w});
          }
          std::stable_sort(goalWords.begin(), goalWords.end(),
                           [](const auto &a, const auto &b) {
                             return a.first > b.first;
                           });
          const auto &infoWords = neighborInfoWords.count(id)
                                      ? neighborInfoWords.at(id)
                                      : goalInfoWords[id];
          const int slots = outlineSubtopicSlots;
          int goalSlots = outlineKeywordLimit - slots;
          if (goalSlots < 1)
            goalSlots = 1;
          std::vector<std::string> out;
          for (int i = 0; i < goalSlots && i < (int)goalWords.size(); ++i)
            out.push_back(goalWords[i].second);
          for (int i = 0; i < slots && i < (int)infoWords.size(); ++i)
            out.push_back(infoWords[i]);
          for (int i = goalSlots;
               i < (int)goalWords.size() && out.size() < outlineKeywordLimit;
               ++i)
            out.push_back(goalWords[i].second);
          for (int i = slots;
               i < (int)infoWords.size() && out.size() < outlineKeywordLimit;
               ++i)
            out.push_back(infoWords[i]);
          orderedWords = std::move(out);
        } else if (prioritizeWords) {
          std::vector<std::pair<double, std::string>> goalWords;
          for (auto &w : ws) {
            if (!goalTokens.count(w))
              continue;
            const double weight = goalTokenWeight.count(w)
                                      ? goalTokenWeight.at(w)
                                      : 1.0;
            goalWords.push_back({weight, w});
          }
          std::stable_sort(goalWords.begin(), goalWords.end(),
                           [](const auto &a, const auto &b) {
                             return a.first > b.first;
                           });
          for (const auto &p : goalWords)
            orderedWords.push_back(p.second);
          const bool goalOnly = phoenix::cfgOr<bool>(
              "mission.outlineGoalOnlyKeywords", false);
          if (!goalOnly) {
            for (auto &w : ws)
              if (!goalTokens.count(w))
                orderedWords.push_back(w);
          }
        } else {
          orderedWords = ws;
        }
        const int kLimit =
            (useSubtopicKeywords &&
             (goalHit.count(id) || neighborInfoWords.count(id)))
                ? outlineKeywordLimit
                : 3;
        std::string kws;
        int kc = 0;
        for (auto &w : orderedWords) {
          if (!outlineWordAllowed(w))
            continue;
          if (kc++)
            kws += ",";
          kws += w;
          if (kc >= kLimit)
            break;
        }
        oss << (cnt + 1) << ". " << (kws.empty() ? ("topic-" + std::to_string(cnt + 1)) : kws)
            << "\n";
        ++cnt;
      }
      oss << "[OUTLINE END]";
      outline = oss.str();
      /* A5 delivery instrument: one line per generated (cache-miss) outline.
         `a5=1` means the dedicated graph-window branch supplied seeds; the
         FNV fingerprint identifies the exact text.  The subsequent
         outline_in_prompt/llamaTextChat lines prove whether it reached the
         model.  This is observability only; no behavior changes. */
      {
        uint64_t outlineFp = 1469598103934665603ULL;
        for (unsigned char ch : outline) {
          outlineFp ^= static_cast<uint64_t>(ch);
          outlineFp *= 1099511628211ULL;
        }
        int outlineItems = static_cast<int>(
            std::count(outline.begin(), outline.end(), '\n')) - 1;
        if (outlineItems < 0)
          outlineItems = 0;
        if (config_.httpLog)
          std::cout << "[a5-delivery] outline_generated chars=" << outline.size()
                    << " items=" << outlineItems
                    << " a5=" << (memeSeedIds.empty() ? 0 : 1)
                    << " fnv=" << std::hex << outlineFp << std::dec << std::endl;
      }
      if (outline.size() > 2048)
        outline.resize(2048);
    }
  } catch (...) {
    outline.clear();
  }
  {
    std::lock_guard<std::mutex> lock(outlineMu_);
#ifdef PHOENIX_RACE_SENTINEL
    race_sentinel::ShadowZone rs_zone_outline_write(
        "GatewayServer::missionOutlineCache_");
#endif
    missionOutlineCache_[goal] = outline;
  }
  return outline;
}

thread_local GatewayServer::AuthError GatewayServer::lastAuthError_{};
thread_local bool GatewayServer::hasAuthError_ = false;

// runGroupWorker 启动组进程工作模式下的本地 RPC 服务。
// 调用方式：通过 group-worker 启动参数进入该函数。
// 实现思路：监听本地端口并按命令分发到组内运行时。
// 注意事项：端口与组配置缺失会直接返回错误码。
static int runGroupWorker(const Config &config) {
  initProcessMemoryReservation();
  std::string groupId = phoenix::resolveConfig<std::string>("main.groupId", "G1", "AI_GROUP_ID");
  if (groupId.empty())
    groupId = "G1";
  int aiCount = std::max(1, phoenix::resolveConfig<int>("main.aiCount", 7, "AI_COUNT"));
  int groupSizeRaw =
      std::max(1, phoenix::resolveConfig<int>("main.groupSize", 7, "AI_GROUP_SIZE"));
  int groupSize = phoenix::planControllerLayout(aiCount, 1, groupSizeRaw)
                      .groupSizes.front();
  int port = 0;
  try {
    port = phoenix::resolveConfig<int>("main.groupWorkerPort", 0, "AI_GROUP_WORKER_PORT");
  } catch (...) {
    port = 0;
  }
  if (port <= 0)
    return 2;

  fs::path lmdbRoot = getProjectRoot() / "lmdb";
  std::string lmdbRootEnv = phoenix::resolveConfig<std::string>("main.lmdbRoot", "", "AI_LMDB_ROOT");
  if (!lmdbRootEnv.empty())
    lmdbRoot = fs::path(lmdbRootEnv);

  std::size_t lmdbMapBytes = phoenix::resolveConfig<std::size_t>("main.lmdbMapBytes", 512ull * 1024ull * 1024ull, "AI_LMDB_MAP_BYTES");
  lmdbMapBytes = std::max<std::size_t>(64ull * 1024ull * 1024ull, lmdbMapBytes);

  ensureDir(config.baseDir);
  if (!config.dbPath.empty()) {
    ensureDir(config.dbPath.parent_path());
  }

#ifdef _WIN32
  WSADATA wsaData{};
  WSAStartup(MAKEWORD(2, 2), &wsaData);
#endif

  SocketHandle serverSock = socket(AF_INET, SOCK_STREAM, 0);
  if (serverSock == kInvalidSocket)
    return 3;
  sockaddr_in addr{};
  addr.sin_family = AF_INET;
  addr.sin_port = htons((uint16_t)port);
  addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  int opt = 1;
#ifdef _WIN32
  setsockopt(serverSock, SOL_SOCKET, SO_REUSEADDR, (const char *)&opt,
             sizeof(opt));
#else
  setsockopt(serverSock, SOL_SOCKET, SO_REUSEADDR, &opt, sizeof(opt));
#endif
  if (bind(serverSock, (sockaddr *)&addr, sizeof(addr)) != 0)
    return 4;
  if (listen(serverSock, 1) != 0)
    return 5;

  SocketHandle client = accept(serverSock, nullptr, nullptr);
  if (client == kInvalidSocket)
    return 6;

  std::shared_ptr<KeyValueStore> kvmStore;
  std::shared_ptr<KeyValueStore> memeStore;
  std::shared_ptr<KeyValueStore> sessionStore;
#ifdef HAVE_SQLITE
  auto db = std::make_shared<Database079>(config.dbPath, lmdbRoot,
                                          config.redisUrl, config.redisCacheDb,
                                          config.redisCachePrefix);
  if (db->open()) {
    kvmStore = db->createStore("kvm");
    memeStore = db->createStore("meme_graph");
    sessionStore = db->createStore("session");
  }
#endif
#ifdef HAVE_LMDB
  if (!Database079::isSqliteStore(kvmStore)) {
    auto lmdbK = std::make_shared<LmdbStore>("kvm", lmdbRoot, lmdbMapBytes);
    auto lmdbM =
        std::make_shared<LmdbStore>("meme_graph", lmdbRoot, lmdbMapBytes);
    auto lmdbS = std::make_shared<LmdbStore>("session", lmdbRoot, lmdbMapBytes);
    if (lmdbK->ok())
      kvmStore = lmdbK;
    if (lmdbM->ok())
      memeStore = lmdbM;
    if (lmdbS->ok())
      sessionStore = lmdbS;
  }
#endif
  if (!kvmStore) {
    kvmStore = std::make_shared<JsonFileStore>("kvm", lmdbRoot);
    memeStore = std::make_shared<JsonFileStore>("meme_graph", lmdbRoot);
    sessionStore = std::make_shared<JsonFileStore>("session", lmdbRoot);
  }

  auto kvmNs = std::make_shared<NamespacedStore>(kvmStore, groupId + ":kvm");
  auto memeNs =
      std::make_shared<NamespacedStore>(memeStore, groupId + ":graph");
  auto sessNs =
      std::make_shared<NamespacedStore>(sessionStore, groupId + ":session");

  std::unordered_map<std::string, std::shared_ptr<RuntimeState>> runtimes;
  std::vector<std::string> controllerNames;
  auto sharedKvm =
      std::make_shared<KVMStore>(kvmNs, config.kvmCacheMaxEntries);
  auto sharedGraph = std::make_shared<MemeGraph>(memeNs);
  for (int i = 0; i < groupSize; i++) {
    std::string name = groupId + "_AI" + std::to_string(i + 1);
    controllerNames.push_back(name);
    runtimes[name] = std::make_shared<RuntimeState>(
        kvmNs, memeNs, sessNs, config, sharedKvm, sharedGraph);
  }

  std::shared_ptr<MemeBarrier> memeBarrier;
  auto getRuntime =
      [&](const std::string &name) -> std::shared_ptr<RuntimeState> {
    auto it = runtimes.find(name);
    if (it == runtimes.end())
      throw std::runtime_error("controller-not-found:" + name);
    return it->second;
  };

  auto safeCall = [&](const std::function<json()> &fn) -> json {
    try {
      return json{{"ok", true}, {"result", fn()}};
    } catch (const std::exception &e) {
      return json{{"ok", false}, {"error", std::string(e.what())}};
    }
  };

  std::vector<uint8_t> requestBytes;
  requestBytes.reserve(8ull * 1024ull * 1024ull);
  while (recvPacket(client, requestBytes, 600000)) {
    json msg;
    try {
      msg = json::from_msgpack(requestBytes);
    } catch (...) {
      continue;
    }
    std::string id = msg.value("id", "");
    std::string cmd = msg.value("cmd", "");
    if (id.empty() || cmd.empty())
      continue;

    int shmProtocol = msg.value("shmProtocolVersion", 1);
    if (shmProtocol > kSharedMemoryProtocolVersion) {
      json unsupported{{"ok", false},
                       {"error", "unsupported-shm-protocol"},
                       {"id", id},
                       {"shmProtocolVersion", kSharedMemoryProtocolVersion},
                       {"requestedProtocol", shmProtocol}};
      auto responseBytes = json::to_msgpack(unsupported);
      sendPacket(client, responseBytes);
      continue;
    }

    json reply = safeCall([&]() -> json {
      if (cmd == "respond") {
        auto rt = getRuntime(msg.value("controllerName", ""));
        return rt->processInput(msg.value("payload", json::object()));
      }
      if (cmd == "metrics") {
        auto rt = getRuntime(msg.value("controllerName", ""));
        auto name = msg.value("controllerName", "");
        return json{
            {"name", name},
            {"online", true},
            {"health",
             json{{"status", "ok"}, {"since", nowEpochMs()}, {"failures", 0}}},
            {"metrics", rt->metrics()},
            {"params", rt->cloneParams()}};
      }
      if (cmd == "cloneParams") {
        auto rt = getRuntime(msg.value("controllerName", ""));
        return rt->cloneParams();
      }
      if (cmd == "applyParams") {
        auto rt = getRuntime(msg.value("controllerName", ""));
        rt->setParams(msg.value("params", json::object()));
        return true;
      }
      if (cmd == "snapshot") {
        auto rt = getRuntime(msg.value("controllerName", ""));
        return rt->toSnapshot();
      }
      if (cmd == "applySnapshot") {
        auto rt = getRuntime(msg.value("controllerName", ""));
        rt->fromSnapshot(msg.value("snapshot", json::object()));
        return true;
      }
      if (cmd == "applySnapshotAll") {
        auto snap = msg.value("snapshot", json::object());
        for (auto &name : controllerNames) {
          getRuntime(name)->fromSnapshot(snap);
        }
        return true;
      }
      if (cmd == "listMetrics") {
        json out = json::array();
        for (auto &name : controllerNames) {
          auto rt = getRuntime(name);
          out.push_back(json{{"name", name},
                             {"online", true},
                             {"health", json{{"status", "ok"},
                                             {"since", nowEpochMs()},
                                             {"failures", 0}}},
                             {"metrics", rt->metrics()},
                             {"params", rt->cloneParams()}});
        }
        return out;
      }
      if (cmd == "ingestDocument") {
        json results = json::array();
        auto doc = msg.value("doc", json::object());
        for (auto &name : controllerNames) {
          results.push_back(getRuntime(name)->ingestDocument(doc));
        }
        return results;
      }
      if (cmd == "ingestDocumentTo") {
        auto rt = getRuntime(msg.value("controllerName", ""));
        return rt->ingestDocument(msg.value("doc", json::object()));
      }
      if (cmd == "ingestDocumentToGroup") {
        json results = json::array();
        auto doc = msg.value("doc", json::object());
        for (auto &name : controllerNames) {
          results.push_back(getRuntime(name)->ingestDocument(doc));
        }
        return results;
      }
      if (cmd == "forgetMemes") {
        json results = json::array();
        auto criteria = msg.value("criteria", json::object());
        for (auto &name : controllerNames) {
          results.push_back(getRuntime(name)->forgetMemes(criteria));
        }
        return results;
      }
      if (cmd == "runtimeCall") {
        auto rt = getRuntime(msg.value("controllerName", ""));
        std::string method = msg.value("method", "");
        auto args = msg.value("args", json::array());
        if (method == "onlineLookup") {
          auto a0 =
              (args.is_array() && args.size() > 0) ? args[0] : json::object();
          auto a1 =
              (args.is_array() && args.size() > 1) ? args[1] : json::object();
          return rt->onlineLookup(a0, a1);
        }
        if (method == "collectRobotsDocuments") {
          json out = json::array();
          auto a0 =
              (args.is_array() && args.size() > 0) ? args[0] : json::object();
          for (auto &d : rt->collectRobotsDocuments(a0)) {
            out.push_back(json{{"id", d.id},
                               {"text", d.text},
                               {"tokens", d.tokens},
                               {"source", d.source},
                               {"file", d.file}});
          }
          return out;
        }
        if (method == "listRobotsFiles")
          return rt->listRobotsFiles();
        if (method == "exportGraphToFile") {
          auto a0 =
              (args.is_array() && args.size() > 0) ? args[0] : json::object();
          auto p = rt->exportGraphToFile(a0);
          return json{{"path", p.string()}};
        }
        if (method == "getSearchConfig")
          return rt->getSearchConfig();
        if (method == "setSearchConfig") {
          auto a0 =
              (args.is_array() && args.size() > 0) ? args[0] : json::object();
          return rt->setSearchConfig(a0);
        }
        if (method == "learnFromDialog") {
          if (args.is_array() && args.size() == 1 && args[0].is_object()) {
            auto obj = args[0];
            return rt->learnFromDialog(obj.value("payload", json::object()),
                                       obj.value("result", json::object()));
          }
          auto a0 =
              (args.is_array() && args.size() > 0) ? args[0] : json::object();
          auto a1 =
              (args.is_array() && args.size() > 1) ? args[1] : json::object();
          return rt->learnFromDialog(a0, a1);
        }
        throw std::runtime_error("runtimeCall not allowed: " + method);
      }
      if (cmd == "memebarrierStart") {
        double th =
            msg.value("maliciousThreshold",
                      phoenix::cfg<double>("memebarrier.maliciousThreshold"));
        if (!memeBarrier) {
          memeBarrier = std::make_shared<MemeBarrier>(
              getRuntime(controllerNames.front()));
        }
        memeBarrier->setThreshold(th);
        memeBarrier->start();
        auto stats = memeBarrier->getStats();
        return json{{"running", true},
                    {"threshold", memeBarrier->threshold()},
                    {"stats", json{{"scans", stats.scans},
                                   {"isolated", stats.isolated},
                                   {"lastScanTime", stats.lastScanTime},
                                   {"lastIsolated", stats.lastIsolated},
                                   {"evaluated", stats.evaluated},
                                   {"candidates", stats.candidates},
                                   {"avgScore", stats.avgScore},
                                   {"maxScore", stats.maxScore},
                                   {"p90Score", stats.p90Score},
                                   {"lastThreshold", stats.lastThreshold},
                                   {"avgDegree", stats.avgDegree},
                                   {"stdDegree", stats.stdDegree},
                                   {"avgOutDegree", stats.avgOutDegree},
                                   {"stdOutDegree", stats.stdOutDegree},
                                   {"scoreHistogram", stats.scoreHistogram}}}};
      }
      if (cmd == "memebarrierStop") {
        if (memeBarrier)
          memeBarrier->stop();
        return json{{"running", false}};
      }
      if (cmd == "memebarrierStats") {
        if (!memeBarrier)
          return json{{"running", false},
                      {"threshold", getModelDefaults().maliciousThreshold},
                      {"stats", nullptr}};
        auto stats = memeBarrier->getStats();
        return json{{"running", memeBarrier->running()},
                    {"threshold", memeBarrier->threshold()},
                    {"stats", json{{"scans", stats.scans},
                                   {"isolated", stats.isolated},
                                   {"lastScanTime", stats.lastScanTime},
                                   {"lastIsolated", stats.lastIsolated},
                                   {"evaluated", stats.evaluated},
                                   {"candidates", stats.candidates},
                                   {"avgScore", stats.avgScore},
                                   {"maxScore", stats.maxScore},
                                   {"p90Score", stats.p90Score},
                                   {"lastThreshold", stats.lastThreshold},
                                   {"avgDegree", stats.avgDegree},
                                   {"stdDegree", stats.stdDegree},
                                   {"avgOutDegree", stats.avgOutDegree},
                                   {"stdOutDegree", stats.stdOutDegree},
                                   {"scoreHistogram", stats.scoreHistogram}}}};
      }
      if (cmd == "memebarrierSetThreshold") {
        double th =
            msg.value("maliciousThreshold",
                      phoenix::cfg<double>("memebarrier.maliciousThreshold"));
        if (!memeBarrier) {
          memeBarrier = std::make_shared<MemeBarrier>(
              getRuntime(controllerNames.front()));
        }
        memeBarrier->setThreshold(th);
        return json{{"threshold", memeBarrier->threshold()}};
      }
      throw std::runtime_error("unknown-cmd:" + cmd);
    });

    reply["id"] = id;
    reply["shmProtocolVersion"] = kSharedMemoryProtocolVersion;
    reply["transport"] = "socket-msgpack-shm2";
    reply["groupId"] = groupId;
    auto responseBytes = json::to_msgpack(reply);
    if (!sendPacket(client, responseBytes))
      break;
  }

  closeSocket(client);
  closeSocket(serverSock);
  return 0;
}

static bool frontendPortAlreadyListening(int port) {
  if (port <= 0)
    return false;
#ifdef _WIN32
  WSADATA wsa{};
  WSAStartup(MAKEWORD(2, 2), &wsa);
  SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
  if (s == INVALID_SOCKET)
    return false;
  struct sockaddr_in addr {};
  addr.sin_family = AF_INET;
  addr.sin_port = htons(static_cast<unsigned short>(port));
  inet_pton(AF_INET, "127.0.0.1", &addr.sin_addr);
  u_long nonblk = 1;
  ioctlsocket(s, FIONBIO, &nonblk);
  const int cr = connect(s, reinterpret_cast<struct sockaddr *>(&addr), sizeof(addr));
  bool busy = (cr == 0);
  if (cr == SOCKET_ERROR) {
    const int err = WSAGetLastError();
    if (err == WSAEWOULDBLOCK || err == WSAEINPROGRESS) {
      fd_set wfds;
      FD_ZERO(&wfds);
      FD_SET(s, &wfds);
      struct timeval tv;
      tv.tv_sec = 0;
      tv.tv_usec = 200000;
      if (select(0, nullptr, &wfds, nullptr, &tv) == 1) {
        int so = 0;
        int sl = sizeof(so);
        getsockopt(s, SOL_SOCKET, SO_ERROR, reinterpret_cast<char *>(&so), &sl);
        busy = (so == 0);
      }
    } else if (err == WSAECONNREFUSED) {
      busy = false;
    }
  }
  closesocket(s);
  return busy;
#else
  int s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
  if (s < 0)
    return false;
  struct sockaddr_in addr {};
  addr.sin_family = AF_INET;
  addr.sin_port = htons(static_cast<unsigned short>(port));
  inet_pton(AF_INET, "127.0.0.1", &addr.sin_addr);
  const int cr = connect(s, reinterpret_cast<struct sockaddr *>(&addr), sizeof(addr));
  const bool busy = (cr == 0);
  close(s);
  return busy;
#endif
}

static bool spawnFrontendProcess() {
  int spawnDepth =
      std::max(0, phoenix::resolveConfig<int>("main.frontendSpawnDepth", 0, "AI_FRONTEND_SPAWN_DEPTH"));
  if (spawnDepth >= 2)
    return false;
  const int fePort =
      phoenix::resolveConfig<int>("frontend_server.port", 5081, "FRONTEND_PORT");
  if (frontendPortAlreadyListening(fePort)) {
    std::cerr << "frontend already listening on :" << fePort
              << "; skip second spawn" << std::endl;
    return true;
  }
  std::string nextDepth = std::to_string(spawnDepth + 1);
  std::string projectRoot = getProjectRoot().string();
#ifdef _WIN32
  char oldSubBuf[64] = {0};
  char oldDepthBuf[64] = {0};
  char oldFrontendHttpLogBuf[64] = {0};
  DWORD oldSubLen = GetEnvironmentVariableA("AI_FRONTEND_SUBPROCESS", oldSubBuf,
                                            (DWORD)sizeof(oldSubBuf));
  DWORD oldDepthLen = GetEnvironmentVariableA(
      "AI_FRONTEND_SPAWN_DEPTH", oldDepthBuf, (DWORD)sizeof(oldDepthBuf));
  DWORD oldFrontendHttpLogLen =
      GetEnvironmentVariableA("FRONTEND_HTTP_LOG", oldFrontendHttpLogBuf,
                              (DWORD)sizeof(oldFrontendHttpLogBuf));
  bool hadSub = oldSubLen > 0 && oldSubLen < sizeof(oldSubBuf);
  bool hadDepth = oldDepthLen > 0 && oldDepthLen < sizeof(oldDepthBuf);
  bool hadFrontendHttpLog =
      oldFrontendHttpLogLen > 0 &&
      oldFrontendHttpLogLen < sizeof(oldFrontendHttpLogBuf);

  SetEnvironmentVariableA("AI_FRONTEND_SUBPROCESS", "1");
  SetEnvironmentVariableA("AI_FRONTEND_SPAWN_DEPTH", nextDepth.c_str());
  STARTUPINFOA si{};
  PROCESS_INFORMATION pi{};
  si.cb = sizeof(si);
  std::string cmdLine = std::string("\"") + g_selfPath + "\" --frontend-only=1";
  BOOL ok = CreateProcessA(nullptr, cmdLine.data(), nullptr, nullptr, FALSE,
                           CREATE_NEW_PROCESS_GROUP, nullptr,
                           projectRoot.empty() ? nullptr : projectRoot.c_str(),
                           &si, &pi);

  if (hadSub)
    SetEnvironmentVariableA("AI_FRONTEND_SUBPROCESS", oldSubBuf);
  else
    SetEnvironmentVariableA("AI_FRONTEND_SUBPROCESS", nullptr);
  if (hadDepth)
    SetEnvironmentVariableA("AI_FRONTEND_SPAWN_DEPTH", oldDepthBuf);
  else
    SetEnvironmentVariableA("AI_FRONTEND_SPAWN_DEPTH", nullptr);
  if (hadFrontendHttpLog)
    SetEnvironmentVariableA("FRONTEND_HTTP_LOG", oldFrontendHttpLogBuf);
  else
    SetEnvironmentVariableA("FRONTEND_HTTP_LOG", nullptr);

  if (!ok)
    return false;
  {
    std::lock_guard<std::mutex> lock(gFrontendProcMu);
    if (gFrontendProcessHandle) {
      DWORD waitCode = WaitForSingleObject(gFrontendProcessHandle, 0);
      if (waitCode == WAIT_TIMEOUT) {
        TerminateProcess(gFrontendProcessHandle, 0);
        WaitForSingleObject(gFrontendProcessHandle, 1500);
      }
      CloseHandle(gFrontendProcessHandle);
      gFrontendProcessHandle = nullptr;
      gFrontendProcessId = 0;
    }
    gFrontendProcessHandle = pi.hProcess;
    gFrontendProcessId = pi.dwProcessId;
    ensureFrontendJobObjectLocked();
    if (gFrontendJobHandle)
      AssignProcessToJobObject(gFrontendJobHandle, gFrontendProcessHandle);
  }
  CloseHandle(pi.hThread);
  return true;
#else
  setenv("AI_FRONTEND_SUBPROCESS", "1", 1);
  setenv("AI_FRONTEND_SPAWN_DEPTH", nextDepth.c_str(), 1);
  pid_t pid = fork();
  if (pid == 0) {
    if (!projectRoot.empty()) {
      std::error_code ec;
      fs::current_path(projectRoot, ec);
    }
    execl(g_selfPath.c_str(), g_selfPath.c_str(), "--frontend-only=1", nullptr);
    _exit(1);
  }
  if (pid > 0) {
    {
      std::lock_guard<std::mutex> lock(gFrontendProcMu);
      gFrontendProcessPid = pid;
    }
    std::thread([pid]() {
      int st = 0;
      waitpid(pid, &st, 0);
      std::lock_guard<std::mutex> lock(gFrontendProcMu);
      if (gFrontendProcessPid == pid)
        gFrontendProcessPid = -1;
    }).detach();
    return true;
  }
  return false;
#endif
}

// main 为程序主入口，负责初始化与模式分派。
// 调用方式：进程启动后由操作系统直接调用。
// 实现思路：加载配置、构建存储与池化组件后启动网关。
// 注意事项：命令行参数可改变进程运行模式。
int main(int argc, char **argv) {
  std::cout << "AI Controller starting..." << std::endl;
  g_selfPath = fs::absolute(fs::path(argv[0])).string();
  std::atexit([]() {
    appendFatalLog("atexit handler invoked (process exiting via normal path)");
  });
  std::atexit(cleanupFrontendProcess);
  std::atexit(cleanupPidFile);
#ifdef _WIN32
  SetConsoleCtrlHandler(onConsoleControl, TRUE);
  SetUnhandledExceptionFilter(onUnhandledException);
#endif
  installFatalHooks(fs::path("runtime_store"));
  Config config;
  std::map<std::string, std::string> args;
  try {
    args = parseArgs(argc, argv);

    /* v10.1 io-decomp: one startup banner when the flag is on, silence when
       off.  This is the isolated-run log evidence for the flag state; the
       per-frame fallback line is emitted by the A4 path itself. */
    {
      const auto ioDecompCfg = phoenix::io::decomp::load();
      if (ioDecompCfg.enabled) {
        std::cout << "[io-decomp] enabled unitQueryDim="
                  << ioDecompCfg.unitQueryDim
                  << " maxHitsPerFrame=" << ioDecompCfg.maxHitsPerFrame
                  << " minWeight=" << ioDecompCfg.minWeight
                  << " graphRadius=" << ioDecompCfg.graphRadius
                  << " aliasTable="
                  << (ioDecompCfg.aliasTable.empty() ? "<identity>"
                                                     : ioDecompCfg.aliasTable)
                  << std::endl;
      }
    }

    int forceExitMs = [&] {
      auto it = args.find("sigint-force-exit-ms");
      if (it != args.end() && !it->second.empty()) {
        try {
          return std::stoi(it->second);
        } catch (...) {
          return 12000;
        }
      }
      return phoenix::resolveConfig<int>("main.sigintForceExitMs", 12000, "AI_SIGINT_FORCE_EXIT_MS");
    }();
    forceExitMs = std::max(1000, std::min(forceExitMs, 600000));
#ifdef _WIN32
    gCtrlForceExitMs.store(static_cast<DWORD>(forceExitMs),
                           std::memory_order_relaxed);
    // Disable watchdog if running as externally managed subprocess (e.g., benchmark)
    bool disableWatchdog = phoenix::resolveConfig<bool>("main.disableWatchdog", false, "AI_DISABLE_WATCHDOG");
    if (args.count("disable-watchdog") != 0 || disableWatchdog) {
      gDisableWatchdog = true;
      std::cout << "[startup] watchdog disabled (externally managed mode)" << std::endl;
    }
#else
    gForceExitMs.store(forceExitMs, std::memory_order_relaxed);
    std::thread([] {
      while (!gInterruptRequested.load(std::memory_order_acquire))
        std::this_thread::sleep_for(std::chrono::milliseconds(50));
      armForceExitWatchdog();
      try {
        phoenix::safety::EmergencyStop::instance().press("SIGINT");
      } catch (...) {
        try {
          drogon::app().quit();
        } catch (...) {
        }
      }
    }).detach();
#endif

    applyFrontendEnvFromArgs(args);

    bool frontendOnlyRequested =
        args.count("frontend-only") != 0 ||
        phoenix::resolveConfig<bool>("main.frontendSubprocess", false, "AI_FRONTEND_SUBPROCESS");
    if (frontendOnlyRequested) {
      writeServiceRolePid("frontend");
      try {
        /* The frontend child must run on the SAME authoritative config as the
           gateway.  This used to be missing: the child returned here before
           loadConfig() ever ran, leaving PhoenixConfig empty and every
           frontend resolveConfig() on its in-code fallback (live symptom:
           /vision/analyze model="ijepa_vith14_1k" embeddingDim=0 while
           jepa.image.variant="video-encoder" in config/phoenix.json). */
        loadSharedRuntimeConfig();
        setupFrontendServer();
        drogon::app().run();
        return 0;
      } catch (const std::exception &e) {
        std::cerr << "frontend-only exception: " << e.what() << std::endl;
        return 1;
      } catch (...) {
        std::cerr << "frontend-only unknown exception" << std::endl;
        return 1;
      }
    }
    fs::path pidPath = fs::path(
        phoenix::resolveConfig<std::string>(
            "main.pidFile",
            (fs::path("runtime_store") / "phoenix_main.pid").string(),
            "AI_PID_FILE"));
    if (args.count("pid-file"))
      pidPath = fs::path(args["pid-file"]);
    std::string pidError;
    if (!acquirePidFile(pidPath, pidError)) {
      std::cerr << "startup blocked: " << pidError << std::endl;
      return 1;
    }
    std::cout << "pid file locked: " << pidPath.string() << std::endl;
    writeServiceRolePid("gateway");
    initProcessMemoryReservation();
    config = loadConfig(argc, argv);
    applyFrontendEnvFromConfig(config);
    installFatalHooks(config.baseDir);
#ifdef _WIN32
    startMemoryTelemetry(config.baseDir);
#endif
  } catch (const std::exception &e) {
    std::cerr << "startup exception: " << e.what() << std::endl;
    return 1;
  } catch (...) {
    std::cerr << "startup unknown exception" << std::endl;
    return 1;
  }
  std::cout << "Configuration loaded. Starting in "
            << (args.count("group-worker") ? "group worker" : "gateway")
            << " mode." << std::endl;
  std::cout << "startup-flags usingOllama="
            << (config.usingOllama ? "true" : "false")
            << " httpLog=" << (config.httpLog ? "true" : "false")
            << " port=" << config.portGateway
            << " studyPort=" << config.portStudy << std::endl;
#ifdef _WIN32
  if (config.httpLog)
    SetEnvironmentVariableA("AI_HTTP_LOG", "true");
#else
  if (config.httpLog)
    setenv("AI_HTTP_LOG", "true", 1);
#endif
  try {
    auto cwd = fs::current_path();
    auto root = getProjectRoot();
    std::string diag = std::string("startup-paths cwd=") + cwd.string() +
                       " projectRoot=" + root.string() +
                       " robotsDir=" + config.robotsDir.string();
    std::cout << diag << std::endl;
    appendFatalLog(diag);
  } catch (...) {
  }
  if (args.count("group-worker")) {
    return runGroupWorker(config);
  }
  ensureDir(config.baseDir);
  ensureDir(config.snapshotDir);
  ensureDir(config.lmdbRoot);
  ensureDir(config.robotsDir);
  if (!config.dbPath.empty()) {
    ensureDir(config.dbPath.parent_path());
  }
  std::cout << "Directories ensured. Initializing storage..." << std::endl;
  std::shared_ptr<KeyValueStore> kvmStore;
  std::shared_ptr<KeyValueStore> memeStore;
  std::shared_ptr<KeyValueStore> sessionStore;

  std::shared_ptr<Database079> db079;
#ifdef HAVE_SQLITE
  db079 = std::make_shared<Database079>(config.dbPath, config.lmdbRoot,
                                        config.redisUrl, config.redisCacheDb,
                                        config.redisCachePrefix);
  if (db079->open()) {
    kvmStore = db079->createStore("kvm");
    memeStore = db079->createStore("meme_graph");
    sessionStore = db079->createStore("session");
  }
#endif
  std::cout << "Storage initialized. Starting gateway server..." << std::endl;
#ifdef HAVE_LMDB
  if (!Database079::isSqliteStore(kvmStore)) {
    auto lmdbK = std::make_shared<LmdbStore>("kvm", config.lmdbRoot,
                                             config.lmdbMapSizeBytes);
    auto lmdbM = std::make_shared<LmdbStore>("meme_graph", config.lmdbRoot,
                                             config.lmdbMapSizeBytes);
    auto lmdbS = std::make_shared<LmdbStore>("session", config.lmdbRoot,
                                             config.lmdbMapSizeBytes);
    if (lmdbK->ok())
      kvmStore = lmdbK;
    if (lmdbM->ok())
      memeStore = lmdbM;
    if (lmdbS->ok())
      sessionStore = lmdbS;
  }
#endif
  std::cout << "Gateway server storage setup complete. Starting application..."
            << std::endl;
  if (!kvmStore) {
    kvmStore = std::make_shared<JsonFileStore>("kvm", config.lmdbRoot);
    memeStore = std::make_shared<JsonFileStore>("meme_graph", config.lmdbRoot);
    sessionStore = std::make_shared<JsonFileStore>("session", config.lmdbRoot);
  }

  // Dedicated world-model storage: shared with frontend_server by default.
  std::shared_ptr<Database079> worldModelDb;
#ifdef HAVE_SQLITE
  {
    fs::path worldModelDbPath = fs::path(phoenix::resolveConfig<std::string>(
        "world_model.storage.db",
        std::string("./runtime_store/frontend_world_model.sqlite"),
        "FRONTEND_WORLDMODEL_DB"));
    fs::path worldModelLegacyDir = fs::path(phoenix::resolveConfig<std::string>(
        "world_model.storage.legacyDir",
        std::string("./lmdb/frontend_world_model"),
        "FRONTEND_WORLDMODEL_LEGACY_DIR"));
    std::string worldModelRedisUrl = phoenix::resolveConfig<std::string>(
        "world_model.storage.redisUrl",
        std::string("redis://127.0.0.1:6379"),
        "FRONTEND_WORLDMODEL_REDIS_URL", "REDIS_URL");
    int worldModelRedisDb = phoenix::resolveConfig<int>(
        "world_model.storage.redisDb", 7, "FRONTEND_WORLDMODEL_REDIS_DB");
    std::string worldModelRedisPrefix = phoenix::resolveConfig<std::string>(
        "world_model.storage.redisPrefix",
        std::string("phoenix:frontend:world"),
        "FRONTEND_WORLDMODEL_REDIS_PREFIX");
    if (!worldModelDbPath.parent_path().empty())
      fs::create_directories(worldModelDbPath.parent_path());
    if (!worldModelLegacyDir.empty())
      fs::create_directories(worldModelLegacyDir);
    worldModelDb = std::make_shared<Database079>(
        worldModelDbPath, worldModelLegacyDir, worldModelRedisUrl,
        worldModelRedisDb, worldModelRedisPrefix);
    worldModelDb->open();
  }
#endif

  // Initialize advanced systems
  std::cout << "Initializing emotion system..." << std::endl;
  phoenix::emotion::EmotionSystem::Config emotionConfig;
  emotionConfig.storageBackend = "sqlite";
  emotionConfig.storagePath = (config.lmdbRoot / "emotion_states.db").string();
  emotionConfig.enabled = true;
  emotionConfig.emotionDecayRate = 0.95f;
  emotionConfig.emotionInfluence = 0.3f;
  emotionConfig.enableRuntimeFineTuning = true;
  /* A5/A15: same storage discipline as the frontend instance. */
  emotionConfig.storageBusyTimeoutMs =
      phoenix::cfgOr<int>("emotion.storageBusyTimeoutMs", 5000);
  emotionConfig.storageMaxRetries =
      phoenix::cfgOr<int>("emotion.storageMaxRetries", 3);
  emotionConfig.storageStatsPath =
      phoenix::cfgOr<std::string>("emotion.storageStatsPath", std::string());
  emotionConfig.vocabTableConfig.vocabTablePath =
      phoenix::cfgOr<std::string>("emotion.vocabTablePath",
                                  "./runtime_store/emotion_vocab_weight_table.json");
  emotionConfig.vocabTableConfig.vocabCachePath =
      phoenix::cfgOr<std::string>("emotion.vocabCachePath",
                                  "./runtime_store/emotion_vocab_cache.json");
  emotionConfig.vocabTableConfig.learningRate =
      phoenix::cfgOr<float>("emotion.learningRate", 0.05f);
  /* v10.1: the trained modulation matrix (8x8 JSON).  Empty = the identity
     (the pre-matrix behaviour); the trained file is the opt-in. */
  emotionConfig.modulationMatrixPath =
      phoenix::cfgOr<std::string>("emotion.modulationMatrixPath",
                                  std::string());
  if (const char *inst = std::getenv("AI_INSTANCE_ID")) {
    if (inst[0] != '\0') {
      const std::string dir = std::string("./runtime_store/peers/") + inst;
      emotionConfig.vocabTableConfig.vocabTablePath =
          dir + "/emotion_vocab_weight_table.json";
      emotionConfig.vocabTableConfig.vocabCachePath =
          dir + "/emotion_vocab_cache.json";
    }
  }
  auto emotionSystem = std::make_shared<phoenix::emotion::EmotionSystem>(emotionConfig);

  std::cout << "Initializing LLM emotion weight adjuster..." << std::endl;
  phoenix::emotion::LlamaCppEmotionWeightAdjuster::Config adjusterConfig;
  adjusterConfig.maxAdjustment = 0.1f;
  auto emotionWeightAdjuster = std::make_shared<phoenix::emotion::LlamaCppEmotionWeightAdjuster>(adjusterConfig);
  phoenix::emotion::LlamaCppEmotionHooks::setWeightAdjuster(emotionWeightAdjuster);

  std::cout << "Initializing plugin system..." << std::endl;
  phoenix::plugin::PluginManager::Config pluginConfig;
  pluginConfig.pluginDirectory = (config.baseDir / "plugins").string();
  pluginConfig.autoLoad = true;
  pluginConfig.hotReload = false;
  ensureDir(fs::path(pluginConfig.pluginDirectory));
  auto pluginManager = std::make_shared<phoenix::plugin::PluginManager>(pluginConfig);

  std::cout << "Initializing modern context system..." << std::endl;
  phoenix::context::ContextWindowConfig contextConfig;
  contextConfig.maxTokens =
      phoenix::cfg<size_t>("context.maxTokens");
  contextConfig.reservedSystemTokens =
      phoenix::cfg<size_t>("context.reservedSystemTokens");
  contextConfig.importanceThreshold =
      phoenix::cfg<float>("context.importanceThreshold");
  contextConfig.similarityThreshold =
      phoenix::cfg<float>("context.similarityThreshold");
  contextConfig.semanticChunkSize =
      phoenix::cfg<size_t>("context.semanticChunkSize");
  contextConfig.strategy = phoenix::context::ContextStrategy::HYBRID;
  contextConfig.enableSemanticSearch =
      phoenix::cfg<bool>("context.enableSemanticSearch");
  contextConfig.enableAttentionSink =
      phoenix::cfg<size_t>("context.attentionSink.sinkTokens") > 0;
  contextConfig.enableHierarchical =
      phoenix::cfg<bool>("context.enableHierarchical");
  auto modernContextManager = std::make_shared<phoenix::context::ModernContextManager>(contextConfig);

  std::cout << "Advanced systems initialized successfully." << std::endl;

  /* module_mount defaults: install the built-in concrete implementation for
     every factory slot unless a module_overrides static registration already
     supplied one.  Overrides always win (install-if-absent); the slots are no
     longer null at runtime, which makes factoryPresence() truthful. */
  {
    auto &registry = module_mount::ModuleRegistry::instance();
    registry.installDefaultRedisSynchronizerFactory(
        [](std::shared_ptr<ControllerPoolBase> p, const std::string &url,
           const std::string &channel) -> std::shared_ptr<IRedisSynchronizer> {
          return std::make_shared<RedisSynchronizer>(std::move(p), url, channel);
        });
    registry.installDefaultStudyEngineFactory(
        [](std::shared_ptr<ControllerPoolBase> p,
           std::shared_ptr<IRedisSynchronizer> redis) -> std::shared_ptr<IStudyEngine> {
          return std::make_shared<StudyEngine>(std::move(p), std::move(redis));
        });
    registry.installDefaultSnapshotManagerFactory(
        [](std::shared_ptr<RuntimeBase> runtime,
           const std::filesystem::path &dir) -> std::shared_ptr<ISnapshotManager> {
          return std::make_shared<SnapshotManager>(std::move(runtime), dir);
        });
    registry.installDefaultPersonaForestAveragerFactory(
        [](const nlohmann::json &options) -> std::shared_ptr<IPersonaForestAverager> {
          return std::make_shared<PersonaForestAverager>(options);
        });
    registry.installDefaultSparkArrayFactory(
        [](std::shared_ptr<ControllerPoolBase> p,
           std::shared_ptr<ShardManager> shards,
           const nlohmann::json &options) -> std::shared_ptr<ISparkArray> {
          return std::make_shared<SparkArray>(std::move(p), std::move(shards),
                                              options);
        });
    registry.installDefaultGatewayServerFactory(
        [](std::shared_ptr<ControllerPoolBase> p,
           std::shared_ptr<ISnapshotManager> snapshots,
           std::shared_ptr<IRedisSynchronizer> redis,
           std::shared_ptr<RotationManager> rotation,
           std::shared_ptr<IStudyEngine> study,
           std::shared_ptr<Database079> db,
           const Config &cfg) -> std::shared_ptr<IGatewayServer> {
          return std::make_shared<GatewayServer>(
              std::move(p), std::move(snapshots), std::move(redis),
              std::move(rotation), std::move(study), std::move(db), cfg);
        });
    std::cout << "[module_mount] factoryPresence="
              << registry.factoryPresence().dump() << std::endl;
  }

  std::shared_ptr<ControllerPoolBase> pool;
  std::shared_ptr<IRedisSynchronizer> redisSync;
  std::shared_ptr<RotationManager> rotation;
  std::shared_ptr<IStudyEngine> study;
  std::cout << "Storage setup complete. Initializing controller pool..."
            << std::endl;
  if (config.groupProc) {
    pool = std::make_shared<GroupProcessPool>(kvmStore, memeStore, sessionStore,
                                              config);
    auto redisFactory =
        module_mount::ModuleRegistry::instance().redisSynchronizerFactory();
    if (redisFactory)
      redisSync = redisFactory(pool, config.redisUrl, config.redisChannel);
    else
      redisSync = std::make_shared<RedisSynchronizer>(pool, config.redisUrl,
                                                      config.redisChannel);
    std::cout << "[Bootstrap] group-proc enabled: one process per group"
              << std::endl;
  } else {
    pool = std::make_shared<ControllerPool>(kvmStore, memeStore, sessionStore,
                                            config);
    if (phoenix::cfgOr<bool>("spark.gnnScheduler.disableRotation", false)) {
      std::cout << "[rotation] disabled by candidate config" << std::endl;
    } else {
      rotation = std::make_shared<RotationManager>(pool);
      rotation->start();
    }
    auto redisFactory =
        module_mount::ModuleRegistry::instance().redisSynchronizerFactory();
    if (redisFactory)
      redisSync = redisFactory(pool, config.redisUrl, config.redisChannel);
    else
      redisSync = std::make_shared<RedisSynchronizer>(pool, config.redisUrl,
                                                      config.redisChannel);
    try {
      redisSync->start();
    } catch (...) {
    }
    auto studyFactory =
        module_mount::ModuleRegistry::instance().studyEngineFactory();
    if (studyFactory)
      study = studyFactory(pool, redisSync);
    else
      study = std::make_shared<StudyEngine>(pool, redisSync);
    study->start();
  }

  std::shared_ptr<ISnapshotManager> snapshots;
  auto snapshotFactory =
      module_mount::ModuleRegistry::instance().snapshotManagerFactory();
  if (snapshotFactory)
    snapshots =
        snapshotFactory(pool->getActive()->runtime(), config.snapshotDir);
  else
    snapshots = std::make_shared<SnapshotManager>(pool->getActive()->runtime(),
                                                  config.snapshotDir);

  bool restoredFromSnapshot = false;
  std::cout
      << "Controller pool initialized. Attempting to restore from snapshot..."
      << std::endl;
  try {
    auto list = snapshots->list();
    std::sort(list.begin(), list.end(), std::greater<>());
    if (!list.empty()) {
      auto snap = snapshots->restore(list[0]);
      restoredFromSnapshot = true;
      if (config.groupProc) {
        if (auto gp = dynamic_cast<GroupProcessPool *>(pool.get())) {
          try {
            gp->applySnapshotAll(snap);
          } catch (...) {
          }
        }
      }
      if (config.syncStandbyOnBoot) {
        try {
          pool->getStandby()->applySnapshot(snap);
        } catch (...) {
        }
        try {
          pool->getValidation()->applySnapshot(snap);
        } catch (...) {
        }
      }
    }
  } catch (...) {
  }

  /* v10.2 warmup fix (doc/v10.1/warmup_gate_fix.md).
     
     The robots warmup is per-document ingest work (SQLite / meme-graph writes,
     256 docs by default).  It used to run INLINE here - before any HTTP
     listener binds - so the listener waited for every document to be written.
     Measured on this box: 88 s on a fresh isolated store, 114 s on a copy of
     the production store, and unbounded in production itself, where each doc's
     write could land in sqlite's automatic WAL checkpoint and fsync the whole
     backlog (captured stack: ingestDocument -> KVMStore::link -> sqlite3_step
     -> sqlite3WalDefaultHook -> sqlite3Checkpoint -> winSync ->
     FlushFileBuffers).  :5096 then never listened inside the 300 s arm budget
     and the boot looked like a silent hang (no crash, no WER, no fatal log).
     The warmup issues NO model calls, so the units server's /phx gate is not
     involved (verified: the units-server log shows only /health during the gap;
     DATABASE_079.cpp now keeps the checkpoint off the writer path).
     
     Run it on a detached worker, the same pattern testsAutoload below already
     uses, so the listener binds first.  Ingest is serialised per runtime by
     the runtime's own state mutex, so an early request only waits for that
     and every document is individually guarded: a slow or failing ingest
     degrades to a logged partial warmup instead of hanging the process.
     Escapes:
       main.robots.warmupAsync=false / AI_ROBOTS_WARMUP_ASYNC=0 -> old order. */
  const bool robotsWarmupAsync = phoenix::resolveConfig<bool>(
      "main.robots.warmupAsync", true, "AI_ROBOTS_WARMUP_ASYNC");
  auto runRobotsWarmup = [pool, warmupLimit = config.robotsWarmupLimit,
                          warmupShuffle = config.robotsWarmupShuffle]() {
    const auto warmStart = std::chrono::steady_clock::now();
    auto elapsedMs = [&warmStart]() -> long long {
      return (long long)std::chrono::duration_cast<std::chrono::milliseconds>(
                 std::chrono::steady_clock::now() - warmStart)
          .count();
    };
    std::size_t ingested = 0;
    std::size_t total = 0;
    try {
      auto docs = pool->getActive()->runtime()->collectRobotsDocuments(
          json{{"limit", warmupLimit}, {"shuffle", warmupShuffle}});
      auto groups = pool->listGroupIds();
      total = docs.size();
      {
        std::ostringstream oss;
        oss << "[boot] robots-warmup collected docs=" << total
            << " groups=" << groups.size() << " collectMs=" << elapsedMs();
        std::cout << oss.str() << std::endl;
      }
      for (auto &doc : docs) {
        std::string key =
            (doc.source.empty() ? (doc.file.empty() ? doc.id : doc.file)
                                : doc.source);
        key += "|" + doc.text.substr(0, 256);
        int idx =
            groups.empty() ? 0 : (int)(hashStrSimple(key) % groups.size());
        std::string target =
            groups.empty()
                ? "G1"
                : (groups[idx].empty() ? (groups.empty() ? "G1" : groups[0])
                                       : groups[idx]);
        std::string source =
            doc.source.empty()
                ? (doc.file.empty() ? "robots:unknown" : ("robots:" + doc.file))
                : doc.source;
        try {
          pool->ingestDocumentToGroup(target, json{{"text", doc.text},
                                                   {"tokens", doc.tokens},
                                                   {"source", source},
                                                   {"file", doc.file},
                                                   {"id", doc.id}});
          ingested++;
        } catch (const std::exception &e) {
          std::ostringstream oss;
          oss << "[boot] robots-warmup doc failed id=" << doc.id
              << " what=" << e.what();
          std::cout << oss.str() << std::endl;
        } catch (...) {
          std::cout << "[boot] robots-warmup doc failed id=" << doc.id
                    << " (unknown)" << std::endl;
        }
        /* progress telemetry: one line per 32 docs, so a slow warmup is
           visible in the boot log instead of looking like a hang. */
        if ((ingested % 32) == 0 && ingested > 0) {
          std::ostringstream oss;
          oss << "[boot] robots-warmup progress " << ingested << "/" << total
              << " elapsedMs=" << elapsedMs();
          std::cout << oss.str() << std::endl;
        }
      }
    } catch (...) {
    }
    {
      std::ostringstream oss;
      oss << "[boot] robots-warmup done ingested=" << ingested
          << "/" << total << " elapsedMs=" << elapsedMs();
      std::cout << oss.str() << std::endl;
    }
  };
  if (config.robotsAutoload && config.robotsWarmupLimit > 0 &&
      !restoredFromSnapshot) {
    std::cout << "Robots autoload enabled. Warming up robots..."
              << (robotsWarmupAsync ? " (async)" : " (inline)") << std::endl;
    if (robotsWarmupAsync)
      std::thread(runRobotsWarmup).detach();
    else
      runRobotsWarmup();
  }
  if (phoenix::cfgOr<bool>("spark.gnnScheduler.bootstrapSurface", false)) {
    try {
      std::string path = phoenix::cfgOr<std::string>(
          "spark.gnnScheduler.bootstrapSurfaceFile", "");
      std::vector<std::string> paras;
      if (!path.empty()) {
        std::ifstream in(path);
        std::string line, cur;
        while (std::getline(in, line)) {
          if (line.find_first_not_of(" \t\r\n") == std::string::npos) {
            if (!cur.empty()) {
              paras.push_back(cur);
              cur.clear();
            }
          } else {
            if (!cur.empty())
              cur += "\n";
            cur += line;
          }
        }
        if (!cur.empty())
          paras.push_back(cur);
      }
      if (!paras.empty()) {
        int idx = 0;
        int seeded = 0;
        const bool separateKvmGraph = phoenix::cfgOr<bool>(
            "spark.gnnScheduler.separateKvmGraph", false);
        for (const auto &gid : pool->listGroupIds()) {
          for (const auto &name : pool->listControllersInGroup(gid)) {
            auto ctrl = pool->getByName(name);
            auto rt =
                std::dynamic_pointer_cast<RuntimeState>(ctrl->runtime());
            if (!rt) {
              ++idx;
              continue;
            }
            const std::string &para = paras[(size_t)idx % paras.size()];
            if (separateKvmGraph &&
                phoenix::cfgOr<bool>(
                    "spark.gnnScheduler.resetPrivateGraphsOnBootstrap", false))
              rt->clearLongTermMemory();
            if (phoenix::cfgOr<bool>(
                    "spark.gnnScheduler.resetSurfaceOnBootstrap", false))
              rt->surfaceLexicon().clear();
            if (separateKvmGraph) {
              rt->ingestDocument(json{
                  {"text", para},
                  {"source", "spark-bootstrap:" + name},
                  {"id", "spark-bootstrap-" + std::to_string(idx)}});
            }
            std::unordered_set<std::string> seenWords;
            for (const auto &w : tokenize(para)) {
              if (w.size() < 2 || !seenWords.insert(w).second)
                continue;
              for (const auto &mid : rt->getWordMemeSetPublic(w))
                rt->surfaceLexicon().learn(mid, para, 1.0);
            }
            ++idx;
            ++seeded;
          }
        }
        std::cout << "Surface bootstrap complete. controllers=" << seeded
                  << " paragraphs=" << paras.size() << std::endl;
      }
    } catch (...) {
    }
  }
  std::cout << "Snapshot restoration complete. Starting gateway server..."
            << std::endl;
  if (config.testsAutoload) {
    std::thread([pool, testsDir = config.testsDir]() {
      try {
        if (!fs::exists(testsDir))
          return;

        std::vector<std::string> files;
        for (auto &e : fs::directory_iterator(testsDir)) {
          if (!e.is_regular_file())
            continue;
          auto ext = e.path().extension().string();
          std::string lowerExt;
          lowerExt.reserve(ext.size());
          for (char c : ext)
            lowerExt.push_back(
                static_cast<char>(std::tolower(static_cast<unsigned char>(c))));
          if (lowerExt == ".txt")
            files.push_back(e.path().filename().string());
        }

        std::sort(files.begin(), files.end());
        const size_t maxFiles = 200;
        const size_t maxFileBytes = 2ull * 1024ull * 1024ull;
        if (files.size() > maxFiles)
          files.resize(maxFiles);

        auto groups = pool->listGroupIds();
        for (auto &f : files) {
          fs::path p = testsDir / f;
          std::error_code ec;
          auto sz = fs::file_size(p, ec);
          if (!ec && sz > maxFileBytes)
            continue;

          std::string text = readTextFile(p);
          if (text.empty())
            continue;
          std::string key = "tests:" + f;

          if (groups.empty()) {
            pool->ingestDocument(json{{"text", text}, {"source", key}});
            continue;
          }

          int idx = (int)(hashStrSimple(key) % groups.size());
          std::string target = groups[idx].empty() ? groups[0] : groups[idx];
          pool->ingestDocumentToGroup(target,
                                      json{{"text", text}, {"source", key}});
        }
      } catch (...) {
      }
    }).detach();
  }
  std::cout << "Gateway server starting..." << std::endl;
  std::shared_ptr<IGatewayServer> gateway;
  auto gatewayFactory =
      module_mount::ModuleRegistry::instance().gatewayServerFactory();
  if (gatewayFactory)
    gateway = gatewayFactory(pool, snapshots, redisSync, rotation, study, db079,
                             config);
  else
    gateway = std::make_shared<GatewayServer>(pool, snapshots, redisSync,
                                              rotation, study, db079, config);
  if (worldModelDb) {
    auto concreteGateway = std::dynamic_pointer_cast<GatewayServer>(gateway);
    if (concreteGateway)
      concreteGateway->setWorldModelDatabase(worldModelDb);
  }
  {
    auto concreteGateway = std::dynamic_pointer_cast<GatewayServer>(gateway);
    if (concreteGateway && emotionSystem)
      concreteGateway->attachEmotionSystem(emotionSystem);
  }
  /* v10.1 meme producer v1: bind the producer to the KVMStore/MemeGraph seams
     once the gateway and its runtime pool exist (flag-gated; no-op when off). */
  {
    auto concreteGateway = std::dynamic_pointer_cast<GatewayServer>(gateway);
    if (concreteGateway) concreteGateway->configureMemeProducer();
  }
  {
    bool frontendEnabled =
        phoenix::resolveConfig<bool>("main.frontendEnabled", true, "AI_FRONTEND_ENABLED");
    bool isFrontendSubprocess =
        phoenix::resolveConfig<bool>("main.frontendSubprocess", false, "AI_FRONTEND_SUBPROCESS");
    if (frontendEnabled && !isFrontendSubprocess &&
        !supervisorManagesChildren()) {
      if (!spawnFrontendProcess()) {
        std::cerr << "frontend subprocess spawn failed" << std::endl;
      }
    }
  }
  if (config.learningWarmup) {
    std::thread([gateway]() {
      try {
        gateway->warmupLearning();
      } catch (...) {
      }
    }).detach();
  }
  if (config.gnnBootstrap || config.transformerBootstrap) {
    int bootstrapDocs = std::max(
        16, config.gnnBootstrap ? config.gnnBootstrapDocs
                                : config.transformerBootstrapDocs);
    std::thread([gateway, bootstrapDocs]() {
      try {
        gateway->bootstrapTransformerFromCorpus(bootstrapDocs);
      } catch (...) {
      }
    }).detach();
  }
  std::cout << "Initialization complete. Listening for requests..."
            << std::endl;
  try {
    gateway->listen();
    appendFatalLog("gateway listen returned normally (unexpected clean exit)");
    std::cerr << "gateway listen returned normally (unexpected clean exit)" << std::endl;
    return 0;
  } catch (const std::exception &e) {
    appendFatalLog(std::string("gateway listen exception: ") + e.what());
    std::cerr << "gateway listen exception: " << e.what() << std::endl;
    return 1;
  } catch (...) {
    appendFatalLog("gateway listen unknown exception");
    std::cerr << "gateway listen unknown exception" << std::endl;
    return 1;
  }
}
