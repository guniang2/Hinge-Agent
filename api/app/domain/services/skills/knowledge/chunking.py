import csv
import io
import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional

from core.config import get_settings


@dataclass
class ChunkPiece:
    """A chunk plus retrieval metadata preserved for citations and debugging."""

    content: str
    metadata: Dict[str, Any] = field(default_factory=dict)


class ChunkingPolicy:
    """Select and run a deterministic splitter based on a user-selected rule."""

    _CODE_EXTENSIONS = {
        ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".rs", ".c", ".cc",
        ".cpp", ".h", ".hpp", ".cs", ".php", ".rb", ".kt", ".swift", ".scala",
        ".sh", ".ps1", ".sql", ".vue", ".svelte", ".css",
    }
    _MARKDOWN_EXTENSIONS = {".md", ".markdown", ".mdx"}
    _STRUCTURED_EXTENSIONS = {".json", ".jsonl", ".yaml", ".yml", ".toml"}
    _CSV_EXTENSIONS = {".csv", ".tsv"}
    _HTML_EXTENSIONS = {".html", ".htm"}
    _LOG_EXTENSIONS = {".log", ".out", ".err"}

    def split(
            self,
            content: str,
            title: str = "",
            source_uri: Optional[str] = None,
            metadata: Optional[Dict[str, Any]] = None,
    ) -> List[ChunkPiece]:
        """Split content using the selected rule, with structure detection as needed."""
        metadata = metadata or {}
        chunking_rule = self.normalize_chunking_rule(metadata.get("chunking_rule"))
        document_type = self.detect_document_type(content, title, source_uri, metadata)

        if chunking_rule == "fixed":
            chunks = self._split_fixed_size(content)
        elif chunking_rule == "recursive":
            chunks = self._split_plain_text(content)
        else:
            chunks = self._split_by_structure(content, document_type)

        for index, chunk in enumerate(chunks):
            chunk.metadata.setdefault("document_type", document_type)
            chunk.metadata["chunking_rule"] = chunking_rule
            chunk.metadata.setdefault("chunking_strategy", chunk.metadata.get("strategy", chunking_rule))
            chunk.metadata["chunk_index"] = index
        return chunks

    @classmethod
    def normalize_chunking_rule(cls, chunking_rule: Optional[Any]) -> str:
        """Normalize public chunking rule names to implementation keys."""
        normalized = str(chunking_rule or "structure").strip().lower()
        aliases = {
            "auto": "structure",
            "document": "structure",
            "documents": "structure",
            "document_structure": "structure",
            "structure": "structure",
            "structural": "structure",
            "fixed_length": "fixed",
            "fixed-size": "fixed",
            "fixed_size": "fixed",
            "fixed": "fixed",
            "token": "fixed",
            "tokens": "fixed",
            "fixed_token": "fixed",
            "recursive_character": "recursive",
            "recursive_char": "recursive",
            "recursive_text": "recursive",
            "recursive": "recursive",
            "text": "recursive",
            "plain": "recursive",
            "markdown": "structure",
            "code": "structure",
            "structured": "structure",
            "table": "structure",
            "log": "structure",
            "html": "structure",
        }
        return aliases.get(normalized, normalized)

    def _split_by_structure(self, content: str, document_type: str) -> List[ChunkPiece]:
        """Split using the best structure-aware splitter for the detected document type."""
        if document_type == "markdown":
            return self._split_markdown(content)
        if document_type == "code":
            return self._split_code(content)
        if document_type == "structured":
            return self._split_structured(content)
        if document_type == "table":
            return self._split_table(content)
        if document_type == "log":
            return self._split_log(content)
        if document_type == "html":
            return self._split_html(content)
        return self._split_plain_text(content)

    def detect_document_type(
            self,
            content: str,
            title: str = "",
            source_uri: Optional[str] = None,
            metadata: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Infer a document type from metadata, extension and content shape."""
        metadata = metadata or {}
        explicit_type = str(metadata.get("document_type") or "").strip().lower()
        if explicit_type:
            return self._normalize_document_type(explicit_type)

        extension = self._extension(title, source_uri)
        if extension in self._MARKDOWN_EXTENSIONS:
            return "markdown"
        if extension in self._CODE_EXTENSIONS:
            return "code"
        if extension in self._STRUCTURED_EXTENSIONS:
            return "structured"
        if extension in self._CSV_EXTENSIONS:
            return "table"
        if extension in self._HTML_EXTENSIONS:
            return "html"
        if extension in self._LOG_EXTENSIONS:
            return "log"

        text = (content or "").strip()
        if re.search(r"(?m)^#{1,6}\s+\S+", text):
            return "markdown"
        if self._looks_like_json(text):
            return "structured"
        if self._looks_like_csv(text):
            return "table"
        if self._looks_like_log(text):
            return "log"
        if self._looks_like_code(text):
            return "code"
        if re.search(r"<(html|body|div|section|article|p|h[1-6])\b", text[:4000], re.I):
            return "html"
        return "text"

    @staticmethod
    def _normalize_document_type(document_type: str) -> str:
        aliases = {
            "md": "markdown",
            "markdown": "markdown",
            "mdx": "markdown",
            "py": "code",
            "js": "code",
            "ts": "code",
            "tsx": "code",
            "sql": "code",
            "code": "code",
            "json": "structured",
            "jsonl": "structured",
            "yaml": "structured",
            "yml": "structured",
            "toml": "structured",
            "structured": "structured",
            "csv": "table",
            "tsv": "table",
            "table": "table",
            "log": "log",
            "html": "html",
            "text": "text",
            "txt": "text",
        }
        return aliases.get(document_type, document_type)

    @staticmethod
    def _extension(title: str, source_uri: Optional[str]) -> str:
        candidates = [title or "", source_uri or ""]
        for value in candidates:
            path = value.split("?", 1)[0].split("#", 1)[0]
            _, extension = os.path.splitext(path)
            if extension:
                return extension.lower()
        return ""

    @staticmethod
    def _looks_like_json(text: str) -> bool:
        if not text or text[0] not in "[{":
            return False
        try:
            json.loads(text)
            return True
        except Exception:
            return False

    @staticmethod
    def _looks_like_csv(text: str) -> bool:
        lines = [line for line in text.splitlines()[:8] if line.strip()]
        if len(lines) < 2:
            return False
        comma_counts = [line.count(",") for line in lines]
        tab_counts = [line.count("\t") for line in lines]
        return max(comma_counts) >= 2 and len(set(comma_counts[:4])) <= 2 or max(tab_counts) >= 2

    @staticmethod
    def _looks_like_log(text: str) -> bool:
        patterns = [
            r"(?m)^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}",
            r"(?m)^\[\d{4}-\d{2}-\d{2}",
            r"(?m)\b(ERROR|WARN|INFO|DEBUG|TRACE)\b",
        ]
        return sum(1 for pattern in patterns if re.search(pattern, text[:8000])) >= 2

    @staticmethod
    def _looks_like_code(text: str) -> bool:
        code_patterns = [
            r"(?m)^\s*(def|class|async def)\s+\w+",
            r"(?m)^\s*(function|const|let|var|interface|type)\s+\w+",
            r"(?m)^\s*(public|private|protected)\s+",
            r"(?m)^\s*(import|from|package|namespace)\s+",
            r"(?m)^\s*CREATE\s+(TABLE|INDEX|VIEW)\b",
        ]
        return sum(1 for pattern in code_patterns if re.search(pattern, text[:8000], re.I)) >= 2

    def _split_markdown(self, content: str) -> List[ChunkPiece]:
        settings = get_settings()
        max_chars = getattr(settings, "rag_markdown_chunk_max_chars", settings.rag_chunk_max_chars)
        overlap = getattr(settings, "rag_markdown_chunk_overlap_chars", settings.rag_chunk_overlap_chars)
        sections: List[tuple[List[str], str]] = []
        stack: List[tuple[int, str]] = []
        current_lines: List[str] = []
        current_path: List[str] = []

        def flush() -> None:
            text = "\n".join(current_lines).strip()
            if text:
                sections.append((list(current_path), text))

        for line in content.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
            match = re.match(r"^(#{1,6})\s+(.+?)\s*$", line)
            if match:
                flush()
                current_lines = [line]
                level = len(match.group(1))
                title = match.group(2).strip()
                stack[:] = [(item_level, item_title) for item_level, item_title in stack if item_level < level]
                stack.append((level, title))
                current_path = [item_title for _, item_title in stack]
            else:
                current_lines.append(line)
        flush()

        if not sections:
            return self._split_plain_text(content)

        chunks: List[ChunkPiece] = []
        for section_path, section_text in sections:
            chunks.extend(self._window_chunks(
                section_text,
                max_chars=max_chars,
                overlap_chars=overlap,
                strategy="markdown_heading",
                extra_metadata={"section_path": section_path},
            ))
        return chunks

    def _split_code(self, content: str) -> List[ChunkPiece]:
        settings = get_settings()
        max_chars = getattr(settings, "rag_code_chunk_max_chars", settings.rag_chunk_max_chars)
        overlap = getattr(settings, "rag_code_chunk_overlap_chars", min(settings.rag_chunk_overlap_chars, 80))
        lines = content.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        boundaries = [0]
        symbol_by_line: Dict[int, str] = {}
        pattern = re.compile(
            r"^\s*(?:async\s+def|def|class|function|interface|type|const|let|var|"
            r"public|private|protected|CREATE\s+(?:TABLE|INDEX|VIEW))\s+([A-Za-z_][\w$]*)",
            re.I,
        )
        for index, line in enumerate(lines):
            match = pattern.match(line)
            if match and index not in boundaries:
                boundaries.append(index)
                symbol_by_line[index] = match.group(1)
        boundaries.append(len(lines))
        boundaries = sorted(set(boundaries))

        chunks: List[ChunkPiece] = []
        for start, end in zip(boundaries, boundaries[1:]):
            block = "\n".join(lines[start:end]).strip()
            if not block:
                continue
            symbol_name = symbol_by_line.get(start)
            chunks.extend(self._window_chunks(
                block,
                max_chars=max_chars,
                overlap_chars=overlap,
                strategy="code_symbol",
                extra_metadata={
                    "line_start": start + 1,
                    "line_end": end,
                    "symbol_name": symbol_name,
                },
            ))
        if not chunks:
            return self._split_plain_text(content)
        return chunks

    def _split_structured(self, content: str) -> List[ChunkPiece]:
        settings = get_settings()
        max_chars = getattr(settings, "rag_structured_chunk_max_chars", settings.rag_chunk_max_chars)
        text = content.strip()
        try:
            data = json.loads(text)
        except Exception:
            return self._window_chunks(
                text,
                max_chars=max_chars,
                overlap_chars=settings.rag_chunk_overlap_chars,
                strategy="structured_text",
            )

        chunks: List[ChunkPiece] = []

        def walk(value: Any, path: str) -> None:
            serialized = json.dumps(value, ensure_ascii=False, indent=2)
            if len(serialized) <= max_chars or not isinstance(value, (dict, list)):
                chunks.append(ChunkPiece(
                    content=serialized,
                    metadata={
                        "strategy": "json_path",
                        "json_path": path,
                    },
                ))
                return
            if isinstance(value, dict):
                for key, child in value.items():
                    walk(child, f"{path}.{key}" if path != "$" else f"$.{key}")
            else:
                for index, child in enumerate(value):
                    walk(child, f"{path}[{index}]")

        walk(data, "$")
        return chunks or self._split_plain_text(content)

    def _split_table(self, content: str) -> List[ChunkPiece]:
        settings = get_settings()
        max_rows = max(1, getattr(settings, "rag_table_chunk_max_rows", 50))
        delimiter = "\t" if "\t" in content.splitlines()[0] else ","
        rows = list(csv.reader(io.StringIO(content), delimiter=delimiter))
        if len(rows) < 2:
            return self._split_plain_text(content)
        header = rows[0]
        data_rows = rows[1:]
        chunks: List[ChunkPiece] = []
        for start in range(0, len(data_rows), max_rows):
            window = data_rows[start:start + max_rows]
            lines = ["columns: " + ", ".join(header)]
            for row_index, row in enumerate(window, start=start + 1):
                values = [
                    f"{name}={value}"
                    for name, value in zip(header, row)
                    if value is not None and str(value).strip()
                ]
                lines.append(f"row {row_index}: " + "; ".join(values))
            chunks.append(ChunkPiece(
                content="\n".join(lines),
                metadata={
                    "strategy": "table_rows",
                    "row_start": start + 1,
                    "row_end": start + len(window),
                    "columns": header,
                },
            ))
        return chunks

    def _split_log(self, content: str) -> List[ChunkPiece]:
        settings = get_settings()
        max_chars = getattr(settings, "rag_log_chunk_max_chars", settings.rag_chunk_max_chars)
        lines = content.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        chunks: List[ChunkPiece] = []
        buffer: List[str] = []
        start_line = 1
        entry_start_pattern = re.compile(
            r"^(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}|\[\d{4}-\d{2}-\d{2}|"
            r"(ERROR|WARN|INFO|DEBUG|TRACE)\b)"
        )

        def flush(end_line: int) -> None:
            text = "\n".join(buffer).strip()
            if text:
                chunks.extend(self._window_chunks(
                    text,
                    max_chars=max_chars,
                    overlap_chars=0,
                    strategy="log_window",
                    extra_metadata={"line_start": start_line, "line_end": end_line},
                ))

        for line_no, line in enumerate(lines, start=1):
            if buffer and entry_start_pattern.search(line) and len("\n".join(buffer)) >= max_chars:
                flush(line_no - 1)
                buffer = []
                start_line = line_no
            buffer.append(line)
        flush(len(lines))
        return chunks or self._split_plain_text(content)

    def _split_html(self, content: str) -> List[ChunkPiece]:
        text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", content)
        text = re.sub(r"(?s)<[^>]+>", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
        return self._split_plain_text(text)

    def _split_plain_text(self, content: str) -> List[ChunkPiece]:
        settings = get_settings()
        return self._window_chunks(
            content,
            max_chars=settings.rag_chunk_max_chars,
            overlap_chars=settings.rag_chunk_overlap_chars,
            strategy="recursive_text",
        )

    def _split_fixed_size(self, content: str) -> List[ChunkPiece]:
        """Split by configured fixed window size without semantic boundary seeking."""
        settings = get_settings()
        return self._fixed_window_chunks(
            content,
            max_chars=settings.rag_chunk_max_chars,
            overlap_chars=settings.rag_chunk_overlap_chars,
            strategy="fixed_token_window",
        )

    def _window_chunks(
            self,
            text: str,
            max_chars: int,
            overlap_chars: int,
            strategy: str,
            extra_metadata: Optional[Dict[str, Any]] = None,
    ) -> List[ChunkPiece]:
        pieces = self._split_text(text, max_chars=max_chars, overlap_chars=overlap_chars)
        chunks: List[ChunkPiece] = []
        cursor = 0
        for piece in pieces:
            start = text.find(piece, cursor)
            if start < 0:
                start = cursor
            end = start + len(piece)
            metadata = {
                "strategy": strategy,
                "start_char": start,
                "end_char": end,
            }
            if extra_metadata:
                metadata.update({key: value for key, value in extra_metadata.items() if value is not None})
            chunks.append(ChunkPiece(content=piece, metadata=metadata))
            cursor = max(start + 1, end - max(0, overlap_chars))
        return chunks

    def _fixed_window_chunks(
            self,
            text: str,
            max_chars: int,
            overlap_chars: int,
            strategy: str,
    ) -> List[ChunkPiece]:
        text = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
        max_chars = max(200, int(max_chars))
        overlap_chars = max(0, min(int(overlap_chars), max_chars // 2))
        if not text:
            return []

        chunks: List[ChunkPiece] = []
        start = 0
        while start < len(text):
            end = min(start + max_chars, len(text))
            piece = text[start:end].strip()
            if piece:
                chunks.append(ChunkPiece(
                    content=piece,
                    metadata={
                        "strategy": strategy,
                        "start_char": start,
                        "end_char": end,
                    },
                ))
            if end >= len(text):
                break
            start = max(end - overlap_chars, start + 1)
        return chunks

    def _split_text(self, text: str, max_chars: int, overlap_chars: int) -> List[str]:
        text = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
        max_chars = max(200, int(max_chars))
        overlap_chars = max(0, min(int(overlap_chars), max_chars // 2))
        if not text:
            return []
        if len(text) <= max_chars:
            return [text]

        chunks: List[str] = []
        start = 0
        while start < len(text):
            end = min(start + max_chars, len(text))
            if end < len(text):
                split_at = self._best_split(text, start, end)
                if split_at > start:
                    end = split_at
            chunk = text[start:end].strip()
            if chunk:
                chunks.append(chunk)
            if end >= len(text):
                break
            start = max(end - overlap_chars, start + 1)
        return chunks

    @staticmethod
    def _best_split(text: str, start: int, end: int) -> int:
        lower_bound = start + max(80, (end - start) // 2)
        separators: Iterable[str] = ("\n\n", "\n", "。", "！", "？", ". ", "; ", ", ", " ")
        best = -1
        for separator in separators:
            pos = text.rfind(separator, lower_bound, end)
            if pos > best:
                best = pos + len(separator)
        return best
