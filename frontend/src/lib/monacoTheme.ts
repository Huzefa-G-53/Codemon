import type { ThemeMode } from "@/store/useThemeStore";

type MonacoInstance = {
  editor: {
    defineTheme: (name: string, themeData: Record<string, unknown>) => void;
  };
};

let definedThemes = false;

export function ensureCodemonMonacoThemes(monaco: MonacoInstance): void {
  if (definedThemes) return;
  definedThemes = true;

  monaco.editor.defineTheme("codemon-dark", {
    base: "vs-dark",
    inherit: true,
    rules: [
      { token: "comment", foreground: "5E5E59", fontStyle: "italic" },
      { token: "keyword", foreground: "E24D28" },
      { token: "type", foreground: "C98A2C" },
      { token: "string", foreground: "8FB996" },
      { token: "number", foreground: "D4C8BE" },
      { token: "identifier", foreground: "EEEDE8" },
    ],
    colors: {
      "editor.background": "#090908",
      "editor.foreground": "#EEEDE8",
      "editorLineNumber.foreground": "#52524E",
      "editorLineNumber.activeForeground": "#EEEDE8",
      "editorCursor.foreground": "#E24D28",
      "editor.selectionBackground": "#E24D2833",
      "editor.lineHighlightBackground": "#141412",
      "editor.lineHighlightBorder": "#1E1E1B",
      "editorIndentGuide.background1": "#1E1E1B",
      "editorIndentGuide.activeBackground1": "#363631",
      "editorWidget.background": "#121211",
      "editorWidget.border": "#2A2A27",
    },
  });

  monaco.editor.defineTheme("codemon-light", {
    base: "vs",
    inherit: true,
    rules: [
      { token: "comment", foreground: "8A8982", fontStyle: "italic" },
      { token: "keyword", foreground: "C93E1B" },
      { token: "type", foreground: "8F5D12" },
      { token: "string", foreground: "1C7C4B" },
      { token: "number", foreground: "2B2B28" },
      { token: "identifier", foreground: "111110" },
    ],
    colors: {
      "editor.background": "#F3F2EC",
      "editor.foreground": "#111110",
      "editorLineNumber.foreground": "#8A8982",
      "editorLineNumber.activeForeground": "#111110",
      "editorCursor.foreground": "#C93E1B",
      "editor.selectionBackground": "#C93E1B26",
      "editor.lineHighlightBackground": "#EAE8E0",
      "editor.lineHighlightBorder": "#D5D2C7",
      "editorIndentGuide.background1": "#DFDDD4",
      "editorIndentGuide.activeBackground1": "#B7B5AA",
      "editorWidget.background": "#EAE8E0",
      "editorWidget.border": "#C7C5BA",
    },
  });
}

export function getCodemonMonacoTheme(theme: ThemeMode): string {
  return theme === "light" ? "codemon-light" : "codemon-dark";
}
