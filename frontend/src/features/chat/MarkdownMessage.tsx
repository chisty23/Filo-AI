import type { ReactNode } from "react";

function normalizeMarkdown(source: string): string {
  // Some model responses escape Markdown delimiters even when they intend formatting.
  return source.replace(/\\([\\`*_{}[\]()#+.!>|~-])/g, "$1");
}

function renderInline(source: string, keyPrefix: string): ReactNode[] {
  const pattern = /(\*\*|__)(.+?)\1|(~~)(.+?)\3|(`)(.+?)\5|(?<!\*)\*([^*\n]+)\*|(?<!_)_([^_\n]+)_|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g;
  const nodes: ReactNode[] = [];
  let cursor = 0;
  let match: RegExpExecArray | null;
  let index = 0;

  while ((match = pattern.exec(source)) !== null) {
    if (match.index > cursor) nodes.push(source.slice(cursor, match.index));
    const key = `${keyPrefix}-${index++}`;
    if (match[1]) nodes.push(<strong key={key}>{match[2]}</strong>);
    else if (match[3]) nodes.push(<del key={key}>{match[4]}</del>);
    else if (match[5]) nodes.push(<code key={key}>{match[6]}</code>);
    else if (match[7]) nodes.push(<em key={key}>{match[7]}</em>);
    else if (match[8]) nodes.push(<em key={key}>{match[8]}</em>);
    else if (match[9] && match[10]) {
      nodes.push(<a key={key} href={match[10]} target="_blank" rel="noreferrer">{match[9]}</a>);
    }
    cursor = pattern.lastIndex;
  }
  if (cursor < source.length) nodes.push(source.slice(cursor));
  return nodes;
}

function isUnorderedList(line: string): boolean {
  return /^\s*[-*+]\s+/.test(line);
}

function isOrderedList(line: string): boolean {
  return /^\s*\d+[.)]\s+/.test(line);
}

export default function MarkdownMessage({ content }: { content: string }) {
  const lines = normalizeMarkdown(content).replace(/\r\n?/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let index = 0;

  while (index < lines.length) {
    const line = lines[index];
    if (!line.trim()) { index += 1; continue; }

    if (/^\s*```/.test(line)) {
      const language = line.trim().slice(3).trim();
      const code: string[] = [];
      index += 1;
      while (index < lines.length && !/^\s*```/.test(lines[index])) code.push(lines[index++]);
      if (index < lines.length) index += 1;
      blocks.push(<pre className="markdown-code" key={`code-${index}`}><code data-language={language || undefined}>{code.join("\n")}</code></pre>);
      continue;
    }

    const heading = /^(#{1,6})\s+(.+)$/.exec(line);
    if (heading) {
      const level = heading[1].length;
      const children = renderInline(heading[2], `heading-${index}`);
      const props = { key: `heading-${index}`, className: "markdown-heading" };
      if (level === 1) blocks.push(<h1 {...props}>{children}</h1>);
      else if (level === 2) blocks.push(<h2 {...props}>{children}</h2>);
      else if (level === 3) blocks.push(<h3 {...props}>{children}</h3>);
      else blocks.push(<h4 {...props}>{children}</h4>);
      index += 1;
      continue;
    }

    if (/^\s*(---+|___+|\*\*\*+)\s*$/.test(line)) {
      blocks.push(<hr key={`hr-${index}`} />);
      index += 1;
      continue;
    }

    if (/^>\s?/.test(line)) {
      const quote: string[] = [];
      while (index < lines.length && /^>\s?/.test(lines[index])) quote.push(lines[index++].replace(/^>\s?/, ""));
      blocks.push(<blockquote key={`quote-${index}`}>{quote.map((part, i) => <p key={i}>{renderInline(part, `quote-${index}-${i}`)}</p>)}</blockquote>);
      continue;
    }

    if (isUnorderedList(line) || isOrderedList(line)) {
      const ordered = isOrderedList(line);
      const items: string[] = [];
      while (index < lines.length && (ordered ? isOrderedList(lines[index]) : isUnorderedList(lines[index]))) {
        items.push(lines[index].replace(ordered ? /^\s*\d+[.)]\s+/ : /^\s*[-*+]\s+/, ""));
        index += 1;
      }
      const List = ordered ? "ol" : "ul";
      blocks.push(<List key={`list-${index}`}>{items.map((item, i) => <li key={i}>{renderInline(item, `list-${index}-${i}`)}</li>)}</List>);
      continue;
    }

    const paragraph: string[] = [line];
    index += 1;
    while (index < lines.length && lines[index].trim() && !/^\s*```/.test(lines[index]) && !/^(#{1,6})\s+/.test(lines[index]) && !/^>\s?/.test(lines[index]) && !isUnorderedList(lines[index]) && !isOrderedList(lines[index]) && !/^\s*(---+|___+|\*\*\*+)\s*$/.test(lines[index])) {
      paragraph.push(lines[index++]);
    }
    blocks.push(<p key={`paragraph-${index}`}>{paragraph.map((part, i) => <span key={i}>{i > 0 && " "}{renderInline(part, `paragraph-${index}-${i}`)}</span>)}</p>);
  }

  return <div className="markdown-message">{blocks}</div>;
}
