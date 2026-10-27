import type { ReactNode } from "react";

import type { WorkspaceFile } from "../types";

interface FileTreeProps {
  files: WorkspaceFile[];
  selectedId: string | null;
  onSelect: (file: WorkspaceFile) => void;
  onCreate: (parentPath: string) => void;
  onDelete: (file: WorkspaceFile) => void;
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

function buildTree(files: WorkspaceFile[]): TreeNode[] {
  const root: TreeNode = { name: "", path: "", file: null, children: [] };

  for (const file of files) {
    const segments = file.path
      .split("/")
      .filter((segment) => segment.length > 0);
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

export function FileTree({
  files,
  selectedId,
  onSelect,
  onCreate,
  onDelete,
}: FileTreeProps) {
  const tree = buildTree(files);

  function renderNodes(nodes: TreeNode[]): ReactNode {
    return (
      <ul className="file-tree__list">
        {nodes.map((node) => {
          const file = node.file;
          const directory = isDirectory(node);

          return (
            <li className="file-tree__item" key={node.path}>
              <div className="file-tree__row">
                {file ? (
                  <button
                    className="file-tree__select"
                    type="button"
                    aria-current={file.id === selectedId ? "true" : undefined}
                    onClick={() => onSelect(file)}
                  >
                    <span className="file-tree__icon" aria-hidden="true">
                      {directory ? "▸" : "·"}
                    </span>
                    <span className="file-tree__name">{node.name}</span>
                  </button>
                ) : (
                  <span className="file-tree__label">
                    <span className="file-tree__icon" aria-hidden="true">
                      ▸
                    </span>
                    <span className="file-tree__name">{node.name}</span>
                  </span>
                )}
                <span className="file-tree__actions">
                  {directory && (
                    <button
                      className="file-tree__action"
                      type="button"
                      aria-label={`New file in ${node.path}`}
                      onClick={() => onCreate(node.path)}
                    >
                      +
                    </button>
                  )}
                  {file && (
                    <button
                      className="file-tree__action"
                      type="button"
                      aria-label={`Delete ${node.path}`}
                      onClick={() => onDelete(file)}
                    >
                      ×
                    </button>
                  )}
                </span>
              </div>
              {node.children.length > 0 && renderNodes(node.children)}
            </li>
          );
        })}
      </ul>
    );
  }

  return (
    <div className="file-tree">
      <div className="file-tree__toolbar">
        <button
          className="button button--ghost button--small"
          type="button"
          onClick={() => onCreate("")}
        >
          New file
        </button>
      </div>
      {tree.length === 0 ? (
        <p className="file-tree__empty">No files yet.</p>
      ) : (
        renderNodes(tree)
      )}
    </div>
  );
}
