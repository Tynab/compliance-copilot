"use client";

import { ArrowUp, Bot, FileSearch, Quote, ShieldCheck, Sparkles, UserRound } from "lucide-react";
import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import { api, describeError } from "../../lib/api";
import { CLASSIFICATION_LABELS } from "../../lib/format";
import { AppShell } from "../components/app-shell";

type Citation = { document_id: string; title: string; classification: string; excerpt: string; page_number?: number | null };
type Answer = { answer: string; citations: Citation[]; answer_mode: "generated" | "extractive" | "none" };
type Message = { role: "user" | "assistant"; content: string; citations?: Citation[]; mode?: Answer["answer_mode"]; error?: boolean };

const SUGGESTIONS = [
  { icon: FileSearch, text: "Ai phê duyệt khoản mua trên 500 triệu?" },
  { icon: Quote, text: "Tóm tắt quy định công tác phí." },
  { icon: ShieldCheck, text: "Nhà cung cấp mới cần những giấy tờ gì?" },
];

const MODE_LABELS: Record<Answer["answer_mode"], string> = {
  generated: "Tổng hợp bởi AI từ các nguồn bên dưới",
  extractive: "Trích nguyên văn từ tài liệu",
  none: "",
};

export default function AssistantPage() {
  return <AppShell><Assistant /></AppShell>;
}

function Assistant() {
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [loading, setLoading] = useState(false);
  const bottom = useRef<HTMLDivElement>(null);

  useEffect(() => bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" }), [messages, loading]);

  async function ask(event?: FormEvent) {
    event?.preventDefault();
    const value = question.trim();
    if (value.length < 3 || loading) return;
    setMessages((items) => [...items, { role: "user", content: value }]);
    setQuestion("");
    setLoading(true);
    try {
      const data = await api<Answer>("/knowledge/ask", { method: "POST", body: { question: value }, timeoutMs: 90_000 });
      setMessages((items) => [...items, { role: "assistant", content: data.answer, citations: data.citations, mode: data.answer_mode }]);
    } catch (caught) {
      setMessages((items) => [...items, { role: "assistant", content: describeError(caught, "Không thể truy xuất lúc này."), error: true }]);
    } finally {
      setLoading(false);
    }
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void ask();
    }
  }

  return (
    <div className="assistant-page">
      <header className="assistant-header">
        <div><span className="enterprise-eyebrow"><Sparkles size={14} /> TRỢ LÝ RAG NỘI BỘ</span><h1>Hỏi KnowledgeOS</h1><p>Câu trả lời chỉ dựa trên các tài liệu bạn được phép truy cập.</p></div>
        <div className="security-pill"><ShieldCheck size={16} />Chỉ dùng ngữ cảnh được phép</div>
      </header>
      <section className="chat-surface">
        <div className="chat-scroll" aria-live="polite">
          {!messages.length ? (
            <div className="assistant-welcome">
              <div className="assistant-symbol"><Bot size={31} /></div>
              <span className="enterprise-eyebrow">SẴN SÀNG TRA CỨU</span>
              <h2>Đặt câu hỏi bằng ngôn ngữ tự nhiên</h2>
              <p>KnowledgeOS lọc quyền trước khi tìm kiếm và chỉ đưa những đoạn bạn được phép xem vào câu trả lời.</p>
              <div className="suggestion-grid">
                {SUGGESTIONS.map(({ icon: Icon, text }) => <button type="button" key={text} onClick={() => setQuestion(text)}><Icon size={19} />{text}</button>)}
              </div>
            </div>
          ) : (
            <div className="message-list">
              {messages.map((message, index) => (
                <article className={`chat-message ${message.role}${message.error ? " error" : ""}`} key={index}>
                  <div className="message-avatar">{message.role === "assistant" ? <Bot size={18} /> : <UserRound size={18} />}</div>
                  <div>
                    <strong>{message.role === "assistant" ? "KnowledgeOS" : "Bạn"}</strong>
                    <p>{message.content}</p>
                    {message.mode && MODE_LABELS[message.mode] && <small className="answer-mode">{MODE_LABELS[message.mode]}</small>}
                    {message.citations?.length ? (
                      <div className="citation-list">
                        <span>Nguồn tham chiếu được phép</span>
                        {message.citations.map((citation, citationIndex) => (
                          <details key={`${citation.document_id}-${citationIndex}`}>
                            <summary>{citation.title}{citation.page_number ? ` · trang ${citation.page_number}` : ""}<em>{CLASSIFICATION_LABELS[citation.classification] ?? citation.classification}</em></summary>
                            <p>{citation.excerpt}</p>
                          </details>
                        ))}
                      </div>
                    ) : null}
                  </div>
                </article>
              ))}
              {loading && <div className="thinking">Đang truy xuất kho tri thức…</div>}
              <div ref={bottom} />
            </div>
          )}
        </div>
        <form className="chat-composer" onSubmit={ask}>
          <textarea value={question} onChange={(event) => setQuestion(event.target.value)} onKeyDown={onKeyDown} maxLength={1000} placeholder="Hỏi về chính sách, quy trình, hợp đồng…" aria-label="Câu hỏi" />
          <button aria-label="Gửi" disabled={question.trim().length < 3 || loading}><ArrowUp size={19} /></button>
          <span>Enter để gửi · Shift + Enter để xuống dòng</span>
        </form>
      </section>
    </div>
  );
}
