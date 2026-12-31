import React, { useEffect, useRef } from "react";
import ReactMarkdown from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import { cn } from "../utils/cn";

interface RichTextProps {
  text: string;
  className?: string;
  compact?: boolean;
  onRenderStatus?: (status: "rendered" | "failed", error?: string) => void;
}

const RichTextInner: React.FC<RichTextProps> = ({
  text,
  className,
  compact = false,
  onRenderStatus,
}) => {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!onRenderStatus) return;
    try {
      const root = containerRef.current;
      const errorNode = root?.querySelector(".katex-error");
      if (errorNode) {
        const message =
          errorNode.getAttribute("title")?.trim() ||
          errorNode.textContent?.trim() ||
          "KaTeX render error";
        onRenderStatus("failed", message);
        return;
      }
      onRenderStatus("rendered");
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      onRenderStatus("failed", message);
    }
  }, [text, onRenderStatus]);

  return (
    <div
      ref={containerRef}
      className={cn(
        compact
          ? "leading-[1.62] break-words [&_.katex]:px-0.5 [&_.katex-display]:my-2 [&_.katex-display]:overflow-x-auto [&_.katex-display]:py-1 [&_.katex]:leading-normal"
          : "leading-[1.9] break-words [&_.katex]:px-0.5 [&_.katex]:text-[1.02em] [&_.katex-display]:my-3.5 [&_.katex-display]:overflow-x-auto [&_.katex-display]:py-2 [&_.katex]:leading-normal",
        className
      )}
    >
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[[rehypeKatex, { strict: false, throwOnError: false }]]}
        components={{
          p: ({ children }) => (
            <p className={compact ? "my-1 leading-[1.55] first:mt-0 last:mb-0" : "my-2.5 leading-[1.82] first:mt-0 last:mb-0"}>
              {children}
            </p>
          ),
          ul: ({ children }) => (
            <ul className={compact ? "list-disc pl-4 space-y-1 my-1" : "list-disc pl-5 space-y-2 my-2.5"}>
              {children}
            </ul>
          ),
          ol: ({ children }) => (
            <ol className={compact ? "list-decimal pl-4 space-y-1 my-1" : "list-decimal pl-5 space-y-2 my-2.5"}>
              {children}
            </ol>
          ),
          li: ({ children }) => <li className={compact ? "leading-[1.5]" : "leading-[1.8]"}>{children}</li>,
          h1: ({ children }) => <h1 className={compact ? "font-bold text-[1.08em] mt-2 mb-1 first:mt-0" : "font-bold text-[1.14em] mt-4 mb-2 first:mt-0"}>{children}</h1>,
          h2: ({ children }) => <h2 className={compact ? "font-bold text-[1.04em] mt-1.5 mb-1 first:mt-0" : "font-bold text-[1.08em] mt-3.5 mb-1.5 first:mt-0"}>{children}</h2>,
          h3: ({ children }) => <h3 className={compact ? "font-semibold text-[1em] mt-1.5 mb-0.5 first:mt-0" : "font-semibold text-[1.02em] mt-3 mb-1 first:mt-0"}>{children}</h3>,
          blockquote: ({ children }) => (
            <blockquote className={compact ? "my-1.5 pl-2.5 border-l-2 border-blue-500/60 opacity-90" : "my-3 pl-3 border-l-3 border-blue-500/60 opacity-90"}>
              {children}
            </blockquote>
          ),
          table: ({ children }) => (
            <div className="my-2 overflow-x-auto rounded-lg border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-900 shadow-sm">
              <table className="w-full text-left border-collapse text-[0.92em]">{children}</table>
            </div>
          ),
          thead: ({ children }) => (
            <thead className="bg-slate-100 dark:bg-slate-800 text-slate-900 dark:text-slate-100">
              {children}
            </thead>
          ),
          tbody: ({ children }) => (
            <tbody className="bg-white dark:bg-slate-900 [&_tr:nth-child(even)]:bg-slate-50 dark:[&_tr:nth-child(even)]:bg-slate-800/45 [&_tr:last-child_td]:border-b-0">
              {children}
            </tbody>
          ),
          th: ({ children }) => (
            <th className="px-2.5 py-1.5 border-b border-r last:border-r-0 border-slate-300 dark:border-slate-600 font-semibold">
              {children}
            </th>
          ),
          td: ({ children }) => (
            <td className="px-2.5 py-1.5 border-b border-r last:border-r-0 border-slate-200 dark:border-slate-700">
              {children}
            </td>
          ),
          code: ({ className: codeClass, children, ...props }) => {
            const isBlock = Boolean(codeClass && codeClass.startsWith("language-"));
            if (isBlock) {
              return (
                <pre className="my-1.5 p-2.5 rounded-lg bg-slate-900 text-slate-100 text-[0.85em] font-mono overflow-x-auto">
                  <code className={codeClass} {...props}>
                    {children}
                  </code>
                </pre>
              );
            }
            return (
              <code
                className="px-1 py-0.5 rounded bg-slate-500/15 font-mono text-[0.88em]"
                {...props}
              >
                {children}
              </code>
            );
          },
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
};

export const RichText = React.memo(RichTextInner);
