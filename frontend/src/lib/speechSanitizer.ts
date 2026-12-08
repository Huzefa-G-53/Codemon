/**
 * Sanitizes Markdown & code-heavy AI Mentor text into natural spoken prose
 * and extracts complete sentences from streaming deltas for low-latency TTS.
 */

export function sanitizeForSpeech(markdown: string): string {
  if (!markdown) return "";

  let text = markdown;

  // Replace fenced code blocks with a natural spoken cue
  text = text.replace(/```[\s\S]*?```/g, " take a look at the code on screen. ");
  // Handle any trailing unclosed code fence when flushing
  text = text.replace(/```[\s\S]*$/g, " take a look at the code on screen. ");

  // Convert Markdown links [label](url) -> label
  text = text.replace(/\[([^\]]+)\]\(([^)]+)\)/g, "$1");

  // Strip inline code backticks while keeping identifier names
  text = text.replace(/`([^`]+)`/g, "$1");

  // Natural C / C++ / Java / Python operator & pointer speech replacements
  text = text
    .replace(/\b0x[0-9a-fA-F]+\b/g, "that memory address")
    .replace(/\bSystem\.out\.println\b/g, "print line")
    .replace(/\bSystem\.out\.print\b/g, "print")
    .replace(/\bnullptr\b/g, "null pointer")
    .replace(/\bNULL\b/g, "null")
    .replace(/::/g, " scope ")
    .replace(/->/g, " arrow ")
    .replace(/!=/g, " not equal to ")
    .replace(/==/g, " equals ")
    .replace(/<=/g, " less than or equal to ")
    .replace(/>=/g, " greater than or equal to ");

  // Strip Markdown headings, blockquotes, list markers, emphasis, horizontal rules, and pipes
  text = text
    .replace(/^\s*#{1,6}\s+/gm, "")
    .replace(/^\s*>\s?/gm, "")
    .replace(/^\s*[-*+]\s+/gm, "")
    .replace(/^\s*[-*_]{3,}\s*$/gm, " ")
    .replace(/[*_~]+/g, "")
    .replace(/\|/g, " ");

  // Normalize punctuation and whitespace
  text = text.replace(/\s+/g, " ").trim();
  return text;
}

export function extractCompleteSentences(buffer: string): {
  sentences: string[];
  remainder: string;
} {
  if (!buffer) {
    return { sentences: [], remainder: "" };
  }

  // Wait if we are currently inside an unclosed fenced code block
  const fenceMatches = buffer.match(/```/g);
  if (fenceMatches && fenceMatches.length % 2 === 1) {
    return { sentences: [], remainder: buffer };
  }

  const sentences: string[] = [];
  let cursor = 0;
  const boundaryRe = /(?:[.!?](?=\s|$)|\n+)/g;
  let match: RegExpExecArray | null;

  while ((match = boundaryRe.exec(buffer)) !== null) {
    const endIdx = match.index + match[0].length;
    const rawChunk = buffer.slice(cursor, endIdx).trim();
    if (rawChunk.length > 0) {
      sentences.push(rawChunk);
    }
    cursor = endIdx;
  }

  return {
    sentences,
    remainder: buffer.slice(cursor),
  };
}
