#RAG 17  TF-IDF 
import os
import re
import time
from dataclasses import dataclass
from typing import List, Dict, Any, Tuple, Optional

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize


@dataclass
class Chunk:
    text: str
    source: str
    chunk_id: int
    heading: str = ""


class RAGIndex:
    def __init__(self, knowledge_dir: str, max_chars: int = 900, overlap: int = 120, min_chunk_chars: int = 60):
        self.knowledge_dir = knowledge_dir
        self.max_chars = max_chars
        self.overlap = overlap
        self.min_chunk_chars = min_chunk_chars
        self.vectorizer: Optional[TfidfVectorizer] = None
        self.tfidf = None
        self.chunks: List[Chunk] = []
        self.meta: Dict[str, Any] = {}

    def _read_md_files(self) -> List[Tuple[str, str]]:
        if not os.path.isdir(self.knowledge_dir):
            raise RuntimeError(f"knowledge_dir not found: {self.knowledge_dir}")
        items = []
        for fn in sorted(os.listdir(self.knowledge_dir)):
            if fn.lower().endswith(".md"):
                path = os.path.join(self.knowledge_dir, fn)
                with open(path, "r", encoding="utf-8") as f:
                    items.append((fn, f.read()))
        return items

    @staticmethod
    def _strip_front_matter(text: str) -> str:
        t = text.lstrip()
        if t.startswith("---"):
            parts = t.split("---", 2)
            if len(parts) >= 3:
                return parts[2]
        return text

    @staticmethod
    def _clean(text: str) -> str:
        text = text.replace("\r", "")
        text = RAGIndex._strip_front_matter(text)
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        lines = []
        for ln in text.split("\n"):
            s = ln.strip()
            if not s:
                lines.append("")
                continue
            if len(s) <= 1:
                continue
            if s.lower() in {"last ned", "les mer", "trykk her", "open", "more"}:
                continue
            lines.append(ln)
        return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()

    @staticmethod
    def _source_keywords(filename: str) -> str:
        name = re.sub(r"^\d+_", "", filename.rsplit(".", 1)[0])
        return name.replace("_", " ").strip()

    def _split_by_headings(self, text: str) -> List[Tuple[str, str]]:
        text = self._clean(text)
        if not text:
            return []
        blocks = []
        cur_heading = ""
        cur_lines = []
        for ln in text.split("\n"):
            m = re.match(r"^(#{1,4})\s+(.*)$", ln.strip())
            if m:
                if cur_lines:
                    blocks.append((cur_heading, "\n".join(cur_lines).strip()))
                cur_heading = m.group(2).strip()
                cur_lines = [ln.strip()]
            else:
                cur_lines.append(ln)
        if cur_lines:
            blocks.append((cur_heading, "\n".join(cur_lines).strip()))
        return blocks

    def _chunk_section(self, section_text: str, source: str, heading: str, start_cid: int) -> Tuple[List[Chunk], int]:
        paras = [p.strip() for p in section_text.split("\n\n") if p.strip()]
        chunks = []
        cid = start_cid
        cur = ""

        def push(txt):
            nonlocal cid
            t = txt.strip()
            if len(t) < self.min_chunk_chars:
                return
            chunks.append(Chunk(text=t, source=source, chunk_id=cid, heading=heading))
            cid += 1

        for p in paras:
            if not cur:
                cur = p
                continue
            if len(cur) + len(p) + 2 <= self.max_chars:
                cur = (cur + "\n\n" + p).strip()
            else:
                push(cur)
                tail = cur[-self.overlap:] if self.overlap > 0 else ""
                cur = (tail + "\n\n" + p).strip() if tail else p
                while len(cur) > self.max_chars:
                    push(cur[:self.max_chars])
                    cur = cur[self.max_chars - self.overlap:].strip()
        if cur:
            push(cur)
        return chunks, cid

    def build(self) -> Dict[str, Any]:
        t0 = time.time()
        files = self._read_md_files()
        all_chunks = []
        cid = 0
        for fn, content in files:
            sections = self._split_by_headings(content)
            if not sections:
                cleaned = self._clean(content)
                if cleaned:
                    sections = [("", cleaned)]
            top_heading = ""
            for h, _ in sections:
                if h:
                    top_heading = h
                    break
            file_kw = self._source_keywords(fn)
            for heading, section_text in sections:
                prefix_parts = []
                if top_heading and top_heading != heading:
                    prefix_parts.append(top_heading)
                if file_kw:
                    prefix_parts.append(file_kw)
                enriched = (" ".join(prefix_parts) + "\n" + section_text) if prefix_parts else section_text
                new_chunks, cid = self._chunk_section(enriched, source=fn, heading=heading, start_cid=cid)
                all_chunks.extend(new_chunks)

        if not all_chunks:
            raise RuntimeError(f"No usable chunks from {self.knowledge_dir}")

        texts = [c.text for c in all_chunks]
        self.vectorizer = TfidfVectorizer(
            lowercase=True,
            strip_accents=None,
            ngram_range=(1, 2),
            min_df=1,
            max_df=0.98,
            sublinear_tf=True,
            token_pattern=r"(?u)\b\w[\wæøåÆØÅ]*\b",
        )
        X = self.vectorizer.fit_transform(texts)
        X = normalize(X, norm="l2", axis=1, copy=False)
        self.chunks = all_chunks
        self.tfidf = X
        self.meta = {
            "retrieval": "tfidf_no_v17",
            "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "chunks": len(self.chunks),
            "vocab_size": len(self.vectorizer.vocabulary_),
            "seconds": round(time.time() - t0, 2),
        }
        print(f"[RAG] Built {len(all_chunks)} chunks, vocab {len(self.vectorizer.vocabulary_)}")
        return self.meta

    def load(self) -> Dict[str, Any]:
        return self.build()

    def retrieve_candidates(self, query: str, n: int = 24) -> List[Dict[str, Any]]:
        if self.tfidf is None or not self.chunks or self.vectorizer is None:
            self.load()
        q = (query or "").strip()
        if not q:
            return []
        q_vec = self.vectorizer.transform([q])
        q_vec = normalize(q_vec, norm="l2", axis=1, copy=False)
        sims = (self.tfidf @ q_vec.T).toarray().ravel().astype(np.float32)
        if sims.size == 0:
            return []
        n = max(1, min(int(n), int(sims.size)))
        idx = np.argpartition(-sims, n - 1)[:n]
        idx = idx[np.argsort(-sims[idx])]
        return [{"score": float(sims[int(i)]), "source": self.chunks[int(i)].source,
                 "chunk_id": self.chunks[int(i)].chunk_id, "heading": self.chunks[int(i)].heading,
                 "text": self.chunks[int(i)].text} for i in idx]
