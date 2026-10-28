import { ChevronDown, ChevronRight, FileCode2, FileText, Folder, FolderOpen } from "lucide-react";
import { useState, type ReactNode } from "react";

import type { WorkspaceFile, WorkspaceFileLanguage } from "../../types";

interface FileTreeProps {
  files: WorkspaceFile[];
  selectedId: string | null;
  expanded: ReadonlySet<string>;
  filter: string;
  onSelect: (file: WorkspaceFile) => void;
  onToggle: (path: string) => void;
  onContextAction?: (file: WorkspaceFile) => void;
}

interface TreeNode {
  name: string;
  path: string;
  file: WorkspaceFile | null;
  children: TreeNode[];
}

function isDirectory(node: TreeNode): boolean {
  return node.file?.kind === "DIR" || node.children.length > 0;
}

function sortNodes(nodes: TreeNode[]): TreeNode[] {
  return [...nodes]
    .sort((a, b) => {
      if (isDirectory(a) !== isDirectory(b)) {
        return isDirectory(a) ? -1 : 1;
      }

      return a.name.localeCompare(b.name);
    })
    .map((node) => ({ ...node, children: sortNodes(node.children) }));
}

/** Builds the visible tree; implicit parent directories are included. */
function buildTree(files: WorkspaceFile[]): TreeNode[] {
  const root: TreeNode = { name: "", path: "", file: null, children: [] };

  for (const file of files) {
    const segments = file.path.split("/").filter(Boolean);
    let current = root;

    segments.forEach((segment, index) => {
      let node = current.children.find((child) => child.name === segment);

      if (!node) {
        node = {
          name: segment,
          path: segments.slice(0, index + 1).join("/"),
          file: null,
          children: [],
        };
        current.children.push(node);
      }

      if (index === segments.length - 1) {
        node.file = file;
      }

      current = node;
    });
  }

  return sortNodes(root.children);
}

function iconFor(file: WorkspaceFile | null, expanded: boolean): ReactNode {
  if (!file || file.kind === "DIR") {
    return expanded ? <FolderOpen size={14} /> : <Folder size={14} />;
  }

  const code: WorkspaceFileLanguage[] = ["VERILOG", "SYSTEMVERILOG", "TCL"];
  return code.includes(file.language as WorkspaceFileLanguage) ? (
    <FileCode2 size={14} />
  ) : (
    <FileText size={14} />
  );
}

/** Collapsible workspace file tree with directory selection. */
export function FileTree({
  files,
  selectedId,
  expanded,
  filter,
  onSelect,
  onToggle,
}: FileTreeProps) {
  const [focusedPath, setFocusedPath] = useState<string | null>(null);
  const tree = buildTree(files);
  const query = filter.trim().toLowerCase();

  function matches(node: TreeNode): boolean {
    if (!query) {
      return true;
    }

    return (
      node.path.toLowerCase().includes(query) ||
      node.children.some((child) => matches(child))
    );
  }

  function renderNodes(nodes: TreeNode[], depth: number): ReactNode {
    return (
      <ul className="file-tree__list" role="group">
        {nodes.filter(matches).map((node) => {
          const directory = isDirectory(node);
          const open = query ? true : expanded.has(node.path);
          const selected = node.file?.id === selectedId;

          return (
            <li key={node.path} role="none">
              <button
                className={`file-tree__row${
                  selected ? " file-tree__row--selected" : ""
                }${focusedPath === node.path ? " file-tree__row--focused" : ""}`}
                type="button"
                role="treeitem"
                aria-expanded={directory ? open : undefined}
                aria-selected={selected}
                aria-level={depth + 1}
                style={{ paddingLeft: `${depth * 0.85 + 0.5}rem` }}
                onClick={() => {
                  setFocusedPath(node.path);
                  if (node.file) {
                    onSelect(node.file);
                  }
                }}
                onDoubleClick={() => directory && onToggle(node.path)}
              >
                <span className="file-tree__chevron" aria-hidden="true">
                  {directory ? (
                    open ? (
                      <ChevronDown size={12} />
                    ) : (
                      <ChevronRight size={12} />
                    )
                  ) : null}
                </span>
                <span className="file-tree__icon" aria-hidden="true">
                  {iconFor(node.file, open)}
                </span>
                <span className="file-tree__name">{node.name}</span>
              </button>
              {directory && open && node.children.length > 0 && (
                <div
                  className="file-tree__chevron-hit"
                  onClick={(event) => {
                    event.stopPropagation();
                  }}
                >
                  {renderNodes(node.children, depth + 1)}
                </div>
              )}
            </li>
          );
        })}
      </ul>
    );
  }

  return (
    <div className="file-tree" role="tree" aria-label="Workspace files">
      {tree.length === 0 ? (
        <p className="file-tree__empty">No files yet.</p>
      ) : (
        renderNodes(tree, 0)
      )}
    </div>
  );
}

export { buildTree };
