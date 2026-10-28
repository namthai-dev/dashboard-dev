import { useEffect, useRef } from "react";
import { basicSetup } from "codemirror";
import { Compartment, EditorState } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { StreamLanguage } from "@codemirror/language";
import { verilog } from "@codemirror/legacy-modes/mode/verilog";
import { oneDark } from "@codemirror/theme-one-dark";

import { useTheme } from "../stores/theme";
import type { WorkspaceFileLanguage } from "../types";

const editableCompartment = new Compartment();
const themeCompartment = new Compartment();

const VERILOG_LANGUAGES: ReadonlySet<WorkspaceFileLanguage> = new Set([
  "VERILOG",
  "SYSTEMVERILOG",
]);

const editorTheme = EditorView.theme({
  "&": {
    color: "var(--ink)",
    backgroundColor: "var(--surface)",
  },
  ".cm-content": {
    minHeight: "20rem",
    fontFamily: 'ui-monospace, "SFMono-Regular", "Menlo", monospace',
    fontSize: "0.82rem",
    lineHeight: "1.6",
  },
  ".cm-gutters": {
    color: "var(--muted)",
    backgroundColor: "var(--canvas)",
    borderRight: "1px solid var(--line)",
  },
  "&.cm-focused": {
    outline: "none",
  },
});

function languageExtension(language: WorkspaceFileLanguage) {
  return VERILOG_LANGUAGES.has(language)
    ? StreamLanguage.define(verilog)
    : [];
}

interface CodeEditorProps {
  value: string;
  language: WorkspaceFileLanguage;
  readOnly: boolean;
  onChange: (value: string) => void;
}

/**
 * CodeMirror editor for a single workspace file.
 *
 * Creates one editor view on mount and destroys it on unmount. External
 * `value` updates replace the document when the editor is not focused.
 */
export function CodeEditor({
  value,
  language,
  readOnly,
  onChange,
}: CodeEditorProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const viewRef = useRef<EditorView | null>(null);
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;
  const applyingExternalValueRef = useRef(false);
  const initialValueRef = useRef(value);
  const initialReadOnlyRef = useRef(readOnly);
  const initialLanguageRef = useRef(language);
  const { resolvedTheme } = useTheme();
  const dark = resolvedTheme === "dark";
  const initialDarkRef = useRef(dark);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) {
      return;
    }

    const view = new EditorView({
      state: EditorState.create({
        doc: initialValueRef.current,
        extensions: [
          basicSetup,
          editableCompartment.of(
            EditorView.editable.of(!initialReadOnlyRef.current),
          ),
          languageExtension(initialLanguageRef.current),
          themeCompartment.of(initialDarkRef.current ? oneDark : editorTheme),
          EditorView.lineWrapping,
          EditorView.contentAttributes.of({
            "aria-label": "File content",
            spellcheck: "false",
          }),
          EditorView.updateListener.of((update) => {
            if (update.docChanged && !applyingExternalValueRef.current) {
              onChangeRef.current(update.state.doc.toString());
            }
          }),
        ],
      }),
      parent: container,
    });
    viewRef.current = view;

    return () => {
      view.destroy();
      viewRef.current = null;
    };
  }, []);

  useEffect(() => {
    const view = viewRef.current;
    if (!view || view.state.doc.toString() === value || view.hasFocus) {
      return;
    }

    applyingExternalValueRef.current = true;
    try {
      view.dispatch({
        changes: { from: 0, to: view.state.doc.length, insert: value },
      });
    } finally {
      applyingExternalValueRef.current = false;
    }
  }, [value]);

  useEffect(() => {
    const view = viewRef.current;
    if (!view) {
      return;
    }

    view.dispatch({
      effects: editableCompartment.reconfigure(
        EditorView.editable.of(!readOnly),
      ),
    });
  }, [readOnly]);

  useEffect(() => {
    const view = viewRef.current;
    if (!view) {
      return;
    }

    view.dispatch({
      effects: themeCompartment.reconfigure(dark ? oneDark : editorTheme),
    });
  }, [dark]);

  return <div className="code-editor" ref={containerRef} />;
}
