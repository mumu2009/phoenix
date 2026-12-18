/* Auto-generated from main.cpp
   Segment: section_before_LmdbStore
   Original lines: 2954-3015 */

/* Raw prose sentences, preserving stopwords and punctuation.  Candidate-only
   surface prose mode; the default tokenized surface path is unchanged. */
static std::vector<std::string> splitProseSentencesRaw(const std::string &text) {
  std::vector<std::string> out;
  std::string cur;
  auto flush = [&]() {
    size_t a = cur.find_first_not_of(" \t\r\n");
    size_t b = cur.find_last_not_of(" \t\r\n");
    if (a != std::string::npos && b != std::string::npos && b >= a)
      out.push_back(cur.substr(a, b - a + 1));
    cur.clear();
  };
  for (size_t i = 0; i < text.size(); ++i) {
    char c = text[i];
    if (c == '\n' || c == '\r') {
      flush();
      continue;
    }
    cur.push_back(c);
    if (c == '.' || c == '!' || c == '?') {
      while (i + 1 < text.size() && (text[i + 1] == '"' || text[i + 1] == '\''))
        cur.push_back(text[++i]);
      flush();
    }
  }
  flush();
  return out;
}

/* extractSurfacePhrases extracts candidate surface phrases from text */
// 调用方式：输入原文与上限，返回去重后的短语列表。
// 实现思路：综合句子切分、token 与 n-gram 进行采样。
// 注意事项：输出数量受 maxPhrases 与文本长度双重约束。
static std::vector<SurfacePhrase> extractSurfacePhrases(const std::string &text,
                                                        int maxPhrases = 24) {
  std::vector<SurfacePhrase> out;
  std::unordered_set<std::string> seen;
  auto push = [&](const std::string &p, double w) {
    std::string s = p;
    s.erase(0, s.find_first_not_of(" \n\r\t"));
    if (s.empty())
      return;
    s.erase(s.find_last_not_of(" \n\r\t") + 1);
    if (s.empty())
      return;
    const bool rawSurface =
        phoenix::cfgOr<bool>("spark.gnnScheduler.rawSurfaceSentences", false);
    if (s.size() < 2 || s.size() > (rawSurface ? 320u : 160u))
      return;
    if (seen.count(s))
      return;
    seen.insert(s);
    out.push_back({s, w});
  };

  if (phoenix::cfgOr<bool>("spark.gnnScheduler.rawSurfaceSentences", false)) {
    for (const auto &s : splitProseSentencesRaw(text))
      push(s, 1.0);
  } else {
    for (const auto &s : splitSentences(text))
      push(s, 1.0);
  }

  auto tokens = tokenize(text);
  for (size_t i = 0; i < tokens.size() && (int)out.size() < maxPhrases; i++) {
    push(tokens[i], 2.0);
    if ((int)out.size() >= maxPhrases)
      return out;
  }

  int maxN = std::min<int>(5, (int)tokens.size());
  for (int n = 2; n <= maxN; n++) {
    for (size_t i = 0; i + n <= tokens.size(); i++) {
      std::ostringstream oss;
      for (int j = 0; j < n; j++) {
        if (j)
          oss << " ";
        oss << tokens[i + j];
      }
      double w = (n == 2 ? 3.0 : (n == 3 ? 2.0 : 1.0));
      push(oss.str(), w);
      if ((int)out.size() >= maxPhrases)
        return out;
    }
  }
  return out;
}

// ------------------ Storage ------------------

// LmdbStore 基于 LMDB 实现键值存储后端。
// 调用方式：以库名与根目录初始化后按 KV 接口读写。
// 实现思路：封装环境/事务操作并统一 JSON 编解码。
// 注意事项：依赖底层文件系统权限与路径可写性。
// 注意事项：异常场景会退化为不可用状态而非崩溃。
// 注意事项：跨进程并发访问需遵循 LMDB 限制。
// Disabled due to pre-existing compilation errors unrelated to LoRA integration
#if 0
#ifdef HAVE_LMDB
#include <lmdb.h>
#endif
#endif
