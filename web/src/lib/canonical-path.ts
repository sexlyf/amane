/**
 * 服务端规范路径拆分: 只接受 Windows 盘符根与 POSIX 根.
 * UNC / 网络设备路径不属于可选路径, 由 API 拒绝; 此处也不将其识别为合法根.
 */

export interface CanonicalPathParts {
  root: string;
  segments: string[];
}

export function splitCanonicalPath(path: string): CanonicalPathParts {
  const parts = path.split("/").filter(Boolean);

  // 双斜杠开头保留为无根非法输入, 绝不解析为 UNC 根.
  if (path.startsWith("//")) {
    return { root: "", segments: parts };
  }

  const drive = path.match(/^([A-Za-z]):\//);
  if (drive) {
    return { root: `${drive[1]}:/`, segments: parts.slice(1) };
  }

  if (path.startsWith("/")) {
    return { root: "/", segments: parts };
  }

  return { root: "", segments: parts };
}

/** 第 index 级 (0 = 根) 的完整路径. */
export function canonicalAncestor(parts: CanonicalPathParts, index: number): string {
  if (index <= 0) return parts.root;
  return parts.root + parts.segments.slice(0, index).join("/");
}
