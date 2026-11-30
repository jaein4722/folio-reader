import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";

// Models often write \( \) and \[ \]; remark-math wants $ and $$.
function normalizeMath(s: string) {
  return s
    .replace(/\\\[([\s\S]+?)\\\]/g, (_, m) => `$$${m}$$`)
    .replace(/\\\(([\s\S]+?)\\\)/g, (_, m) => `$${m}$`);
}

export default function Markdown({ text, onPage }: { text: string; onPage?: (p: number) => void }) {
  // turn [p.3] into clickable page links
  const withLinks = normalizeMath(text).replace(/\[p\.\s?(\d+)\]/g, (_, n) => `[p.${n}](#page-${n})`);
  return (
    <div className="md">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[rehypeKatex]}
        components={{
          a: ({ href, children }) => {
            const m = href?.match(/^#page-(\d+)$/);
            if (m) return <a className="pref" href="#" onClick={(e) => { e.preventDefault(); onPage?.(+m[1]); }}>{children}</a>;
            return <a href={href} target="_blank" rel="noreferrer">{children}</a>;
          },
        }}
      >{withLinks}</ReactMarkdown>
    </div>
  );
}
