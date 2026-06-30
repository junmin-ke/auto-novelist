"use client";

import { useEditor, EditorContent } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import Placeholder from "@tiptap/extension-placeholder";
import Typography from "@tiptap/extension-typography";
import { useEffect, useRef } from "react";

interface ChapterEditorProps {
  content: string;
  onUpdate?: (html: string, text: string) => void;
  editable?: boolean;
  placeholder?: string;
  streamingChunk?: string | null;
}

export default function ChapterEditor({
  content,
  onUpdate,
  editable = true,
  placeholder = "AI 将在这里逐字生成章节内容...",
  streamingChunk,
}: ChapterEditorProps) {
  const streamingRef = useRef<string | null>(null);

  const editor = useEditor({
    extensions: [
      StarterKit.configure({
        heading: { levels: [1, 2, 3] },
      }),
      Placeholder.configure({ placeholder }),
      Typography,
    ],
    content,
    editable,
    editorProps: {
      attributes: {
        class:
          "prose prose-stone max-w-none focus:outline-none min-h-[60vh] leading-relaxed text-base",
      },
    },
    onUpdate: ({ editor }) => {
      if (onUpdate) {
        onUpdate(editor.getHTML(), editor.getText());
      }
    },
  });

  // Handle streamed content — append chunks to the end
  useEffect(() => {
    if (streamingChunk && editor) {
      // Append streaming chunk at the current cursor position
      const { from, to } = editor.state.selection;
      const isAtEnd = from === to && from >= editor.state.doc.content.size - 2;

      if (isAtEnd) {
        editor
          .chain()
          .focus()
          .insertContentAt(editor.state.doc.content.size, streamingChunk)
          .run();
      }
    }
  }, [streamingChunk, editor]);

  // Reset content when switching chapters
  useEffect(() => {
    if (editor && content !== editor.getHTML()) {
      editor.commands.setContent(content || "");
    }
  }, [content, editor]);

  if (!editor) {
    return (
      <div className="flex items-center justify-center min-h-[60vh] text-muted-foreground">
        加载编辑器中...
      </div>
    );
  }

  return (
    <div className="relative">
      <EditorContent editor={editor} />
    </div>
  );
}
