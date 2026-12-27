import { Check, Copy } from "lucide-react";
import { memo, type ReactNode, useRef, useState } from "react";
import Markdown from "react-markdown";
import highlight from "rehype-highlight";
import gfm from "remark-gfm";

function CodeBlock({ children }: { children: ReactNode }) {
  const code = useRef<HTMLPreElement>(null);
  const [copied, setCopied] = useState(false);
  return (
    <div className="code">
      <button
        type="button"
        className="icon"
        aria-label="Copy code"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(code.current?.textContent || "");
            setCopied(true);
            setTimeout(() => setCopied(false), 1800);
          } catch {
            window.alert("Copy unavailable. Select the code and copy manually.");
          }
        }}
      >
        {copied ? <Check /> : <Copy />}
      </button>
      <pre ref={code}>{children}</pre>
    </div>
  );
}

export default memo(function MessageBody({ text }: { text: string }) {
  return (
    <div className="markdown">
      <Markdown
        remarkPlugins={[gfm]}
        rehypePlugins={[highlight]}
        skipHtml
        components={{
          img: ({ alt }) => <span>{alt}</span>,
          a: ({ href, children }) =>
            href && /^https?:\/\//i.test(href) ? (
              <a
                href={href}
                target="_blank"
                rel="noreferrer noopener"
                title={href}
                onClick={(e) => {
                  if (!confirm(`Open this external link?\n\n${href}`)) e.preventDefault();
                }}
              >
                {children}
              </a>
            ) : (
              <span>{children}</span>
            ),
          pre: ({ children }) => <CodeBlock>{children}</CodeBlock>,
          table: ({ children }) => (
            <div className="table">
              <table>{children}</table>
            </div>
          ),
        }}
      >
        {text}
      </Markdown>
    </div>
  );
});
