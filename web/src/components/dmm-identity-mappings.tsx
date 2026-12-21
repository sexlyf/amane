import {
  Alert,
  Button,
  Checkbox,
  Group,
  Pagination,
  Paper,
  Stack,
  Table,
  Tabs,
  Text,
  TextInput,
  Title,
} from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { apiFetch } from "@/lib/api-token";

type Kind = "actors" | "tags";
type Entry = { name: string; id: string } | { name: string; ids: string[] };
type Conflict = { group_id: number; reason: "name" | "id"; old?: Entry; new?: Entry };
const pageSize = 30;
const conflictPageSize = 10;

function idsOf(entry: Entry): string[] {
  return "ids" in entry ? entry.ids : [entry.id];
}
function errorText(error: unknown): string {
  const raw = error instanceof Error ? error.message : String(error);
  try {
    const parsed = JSON.parse(raw) as { detail?: unknown };
    if (typeof parsed.detail === "string") return parsed.detail;
  } catch {
    // Keep the original response text.
  }
  return raw.replace(/^Error: /, "");
}
async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(url, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...init?.headers,
    },
  });
  if (!response.ok) throw new Error(await response.text());
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
function entryPayload(kind: Kind, name: string, value: string): Entry {
  return kind === "actors"
    ? { name, id: value.trim() }
    : {
        name,
        ids: value
          .split(/[,，]/)
          .map((item) => item.trim())
          .filter(Boolean),
      };
}
function entryValue(entry: Entry): string {
  return idsOf(entry).join(", ");
}

export function DmmIdentityMappings({
  kind,
  apiBase = "/api/uncollected-dmm-scenes/mapping-admin",
  titleOverride,
  excelImportEnabled = true,
  showTitle = true,
  showTagImportHint = true,
}: {
  kind: Kind;
  apiBase?: string;
  titleOverride?: string;
  excelImportEnabled?: boolean;
  showTitle?: boolean;
  showTagImportHint?: boolean;
}) {
  const qc = useQueryClient();
  const actorMode = kind === "actors";
  const title = titleOverride ?? (actorMode ? "演员映射" : "TAG映射");
  const nameLabel = actorMode ? "演员名称" : "中文 TAG";
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<string[]>([]);
  const [batchDeleting, setBatchDeleting] = useState(false);
  const selectionAnchor = useRef<string | null>(null);
  const [draftName, setDraftName] = useState("");
  const [draftIds, setDraftIds] = useState("");
  const [editingName, setEditingName] = useState<string | null>(null);
  const [editName, setEditName] = useState("");
  const [editingIds, setEditingIds] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [conflictSearch, setConflictSearch] = useState("");
  const [conflictPage, setConflictPage] = useState(1);
  const [conflictDrafts, setConflictDrafts] = useState<Record<string, Entry>>({});
  const [mode, setMode] = useState<"merge" | "replace">("merge");
  const jsonRef = useRef<HTMLInputElement>(null);
  const excelRef = useRef<HTMLInputElement>(null);
  const queryKey = ["identity-mappings", apiBase, kind, search, page];
  const query = useQuery({
    queryKey,
    queryFn: () =>
      request<{ items: Entry[]; total: number }>(
        `${apiBase}/${kind}?search=${encodeURIComponent(search)}&limit=${pageSize}&offset=${(page - 1) * pageSize}`,
      ),
  });
  const conflictsQueryKey = ["identity-mapping-conflicts", apiBase, kind];
  const conflictsQuery = useQuery({
    queryKey: conflictsQueryKey,
    queryFn: () => request<Conflict[]>(`${apiBase}/${kind}/conflicts`),
  });
  const conflicts = conflictsQuery.data ?? [];
  async function reloadConflicts() {
    await qc.invalidateQueries({ queryKey: conflictsQueryKey });
  }
  useEffect(() => {
    if (!message) return;
    const timer = window.setTimeout(() => setMessage(null), 5000);
    return () => window.clearTimeout(timer);
  }, [message]);
  const pageCount = Math.max(1, Math.ceil((query.data?.total ?? 0) / pageSize));
  const visibleEntries = query.data?.items ?? [];
  const allVisibleSelected =
    visibleEntries.length > 0 && visibleEntries.every((entry) => selected.includes(entry.name));
  const someVisibleSelected = visibleEntries.some((entry) => selected.includes(entry.name));
  const filteredConflicts = conflicts.filter((item) => {
    if (!conflictSearch.trim()) return true;
    const needle = conflictSearch.trim();
    return [item.old, item.new].some(
      (entry) => entry && (entry.name.includes(needle) || entryValue(entry).includes(needle)),
    );
  });
  const conflictPageCount = Math.max(1, Math.ceil(filteredConflicts.length / conflictPageSize));
  const visibleConflicts = filteredConflicts.slice(
    (conflictPage - 1) * conflictPageSize,
    conflictPage * conflictPageSize,
  );
  const conflictCount = conflicts.reduce(
    (sum, item) => sum + Number(Boolean(item.old)) + Number(Boolean(item.new)),
    0,
  );
  const refresh = () =>
    void qc.invalidateQueries({ queryKey: ["identity-mappings", apiBase, kind] });
  const saveNew = useMutation({
    mutationFn: () =>
      request<Entry>(`${apiBase}/${kind}`, {
        method: "PUT",
        body: JSON.stringify(entryPayload(kind, draftName, draftIds)),
      }),
    onSuccess: () => {
      setDraftName("");
      setDraftIds("");
      setMessage(`新增${title}成功`);
      refresh();
    },
    onError: (error) => setMessage(`新增失败：${errorText(error)}`),
  });
  const saveEdit = useMutation({
    mutationFn: () =>
      request<Entry>(`${apiBase}/${kind}`, {
        method: "PUT",
        body: JSON.stringify({
          ...entryPayload(kind, editName, editingIds),
          original_name: editingName,
        }),
      }),
    onSuccess: () => {
      setEditingName(null);
      setEditName("");
      setEditingIds("");
      setSelected((current) => current.filter((name) => name !== editingName));
      selectionAnchor.current = null;
      setMessage(`${title}修改已保存`);
      refresh();
    },
    onError: (error) => setMessage(`保存失败：${errorText(error)}`),
  });
  async function remove(entry: Entry) {
    const url = `${apiBase}/${kind}/${encodeURIComponent(entry.name)}`;
    try {
      await request(url, { method: "DELETE" });
      setSelected((current) => current.filter((name) => name !== entry.name));
      setMessage("映射已删除");
      refresh();
    } catch (error) {
      setMessage(`删除失败：${errorText(error)}`);
    }
  }
  async function batchRemoveSelected() {
    if (!selected.length || batchDeleting) return;
    const targets = [...selected];
    const deleted: string[] = [];
    setBatchDeleting(true);
    try {
      // Mapping stores are file-backed; delete sequentially to avoid concurrent read-modify-write races.
      for (const name of targets) {
        try {
          await request(`${apiBase}/${kind}/${encodeURIComponent(name)}`, { method: "DELETE" });
          deleted.push(name);
        } catch {
          // Continue deleting the remaining selected entries.
        }
      }
      setSelected((current) => current.filter((name) => !deleted.includes(name)));
      selectionAnchor.current = null;
      setMessage(
        deleted.length === targets.length
          ? `已删除 ${deleted.length} 条映射`
          : `批量删除完成：成功 ${deleted.length} 条，失败 ${targets.length - deleted.length} 条`,
      );
      refresh();
    } finally {
      setBatchDeleting(false);
    }
  }
  async function importFile(file: File, format: "json" | "excel") {
    try {
      let result: { added?: string[]; conflicts?: Conflict[] };
      if (format === "json") {
        const raw = await file.text();
        result = await request<{ added?: string[]; conflicts?: Conflict[] }>(
          `${apiBase}/${kind}/import?mode=${mode}`,
          { method: "POST", body: raw },
        );
      } else {
        const form = new FormData();
        form.append("file", file);
        result = await request<{ added?: string[]; conflicts?: Conflict[] }>(
          `${apiBase}/actors/import-excel?mode=${mode}`,
          { method: "POST", body: form },
        );
      }
      await reloadConflicts();
      setConflictPage(1);
      setSelected([]);
      selectionAnchor.current = null;
      setMessage(
        `导入完成：新增 ${result.added?.length ?? 0} 条，冲突 ${result.conflicts?.length ?? 0} 组`,
      );
      refresh();
    } catch (error) {
      setMessage(`${format === "excel" ? "Excel" : "JSON"} 导入失败：${errorText(error)}`);
    }
  }
  function updateConflictDraft(groupId: number, side: "old" | "new", value: Entry) {
    setConflictDrafts((current) => ({ ...current, [`${groupId}:${side}`]: value }));
  }
  async function saveConflict(groupId: number, side: "old" | "new", entry: Entry) {
    try {
      const items = await request<Conflict[]>(`${apiBase}/${kind}/conflicts/save`, {
        method: "POST",
        body: JSON.stringify({ group_id: groupId, side, entry }),
      });
      qc.setQueryData(conflictsQueryKey, items);
      setConflictDrafts({});
      setMessage("冲突记录已保存并加入正式映射");
      refresh();
    } catch (error) {
      setMessage(`冲突记录保存失败：${errorText(error)}`);
    }
  }
  async function deleteConflict(groupId: number, side: "old" | "new") {
    try {
      const items = await request<Conflict[]>(`${apiBase}/${kind}/conflicts`, {
        method: "PUT",
        body: JSON.stringify({ group_id: groupId, side, entry: null }),
      });
      qc.setQueryData(conflictsQueryKey, items);
      setConflictDrafts({});
    } catch (error) {
      setMessage(`冲突记录删除失败：${errorText(error)}`);
    }
  }

  return (
    <Stack gap="md" pb={80}>
      <div>
        {showTitle && <Title order={3}>{title}</Title>}
        <Text c="dimmed" size="sm">
          {actorMode
            ? "维护演员名称与唯一 ID 的对应关系；同名不同 ID、同 ID 不同名均进入冲突复查。"
            : "维护中文 TAG 与 ID 的对应关系；一个中文 TAG 可以对应多个 ID，同名导入记录一律进入冲突复查。"}
        </Text>
      </div>
      <Paper p="md" withBorder>
        <Stack gap="sm">
          <Group grow align="end">
            <TextInput
              label={
                <Group gap={6}>
                  <span>{`${nameLabel}检索`}</span>
                  {!actorMode && showTagImportHint && (
                    <Text size="xs" c="dimmed">
                      多个 ID 使用英文逗号分隔
                    </Text>
                  )}
                </Group>
              }
              placeholder={`输入${nameLabel}或 ID`}
              value={search}
              onChange={(event) => {
                setSearch(event.currentTarget.value);
                setPage(1);
                setSelected([]);
                selectionAnchor.current = null;
              }}
            />
            <Text size="sm" c="dimmed">
              共 {query.data?.total ?? 0} 条
            </Text>
          </Group>
          <Group align="end">
            <Text size="sm" c="dimmed">
              导入方式
            </Text>
            <Button
              size="sm"
              variant={mode === "merge" ? "filled" : "default"}
              onClick={() => setMode("merge")}
            >
              合并导入
            </Button>
            <Button
              size="sm"
              color={mode === "replace" ? "orange" : "gray"}
              variant={mode === "replace" ? "filled" : "default"}
              onClick={() => setMode("replace")}
            >
              整体替换
            </Button>
            <Button
              variant="light"
              onClick={() => {
                if (mode === "replace" && !window.confirm(`整体替换会覆盖全部${title}，确定继续？`))
                  return;
                jsonRef.current?.click();
              }}
            >
              JSON 导入
            </Button>
            {actorMode && excelImportEnabled && (
              <Button
                variant="light"
                onClick={() => {
                  if (
                    mode === "replace" &&
                    !window.confirm("整体替换会覆盖全部演员映射，确定继续？")
                  )
                    return;
                  excelRef.current?.click();
                }}
              >
                Excel 导入
              </Button>
            )}
            <Button component="a" variant="light" href={`${apiBase}/${kind}/export`}>
              JSON 导出
            </Button>
            <input
              ref={jsonRef}
              hidden
              type="file"
              accept=".json,application/json"
              onChange={(event) => {
                const file = event.currentTarget.files?.[0];
                if (file) void importFile(file, "json");
                event.currentTarget.value = "";
              }}
            />
            {actorMode && excelImportEnabled && (
              <input
                ref={excelRef}
                hidden
                type="file"
                accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                onChange={(event) => {
                  const file = event.currentTarget.files?.[0];
                  if (file) void importFile(file, "excel");
                  event.currentTarget.value = "";
                }}
              />
            )}
          </Group>
        </Stack>
      </Paper>
      {message && <Alert>{message}</Alert>}
      {conflictsQuery.isError && (
        <Alert color="red">冲突列表读取失败：{errorText(conflictsQuery.error)}</Alert>
      )}
      <Paper p="md" withBorder>
        <Stack gap="sm">
          <Title order={4}>新增映射</Title>
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "minmax(0, 1fr) minmax(0, 1fr) auto",
              gap: "var(--mantine-spacing-sm)",
              alignItems: "end",
            }}
          >
            <TextInput
              label={nameLabel}
              value={draftName}
              onChange={(event) => setDraftName(event.currentTarget.value)}
            />
            <TextInput
              label="ID"
              placeholder={actorMode ? "输入一个 ID" : "多个 ID 使用逗号分隔"}
              value={draftIds}
              onChange={(event) => setDraftIds(event.currentTarget.value)}
            />
            <Button
              loading={saveNew.isPending}
              disabled={!draftName.trim() || !draftIds.trim()}
              onClick={() => saveNew.mutate()}
            >
              新增
            </Button>
          </div>
        </Stack>
      </Paper>
      <Tabs defaultValue="existing" keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="existing">现有映射</Tabs.Tab>
          <Tabs.Tab value="conflicts">映射冲突复查（{conflictCount}）</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="existing" pt="md">
          <Paper p="md" withBorder>
            <Stack gap="sm">
              <Group justify="space-between">
                <Text size="sm">已选 {selected.length} 条</Text>
                <Button
                  size="xs"
                  color="red"
                  variant="light"
                  disabled={!selected.length || batchDeleting}
                  loading={batchDeleting}
                  onClick={() => {
                    if (window.confirm(`确定删除选中的 ${selected.length} 条映射？`)) {
                      void batchRemoveSelected();
                    }
                  }}
                >
                  批量删除
                </Button>
              </Group>
              <Text size="xs" c="dimmed">
                勾选起点后按住 Shift 再勾选终点，可选择当前页范围。
              </Text>
              {query.isLoading ? (
                <Text>加载中…</Text>
              ) : (
                <Table.ScrollContainer minWidth={560}>
                  <Table striped highlightOnHover>
                    <Table.Thead>
                      <Table.Tr>
                        <Table.Th w={44}>
                          <Checkbox
                            aria-label="选择当前页"
                            checked={allVisibleSelected}
                            indeterminate={someVisibleSelected && !allVisibleSelected}
                            onChange={(event) => {
                              const checked = event.currentTarget.checked;
                              selectionAnchor.current = null;
                              setSelected((current) =>
                                checked
                                  ? [
                                      ...new Set([
                                        ...current,
                                        ...visibleEntries.map((entry) => entry.name),
                                      ]),
                                    ]
                                  : current.filter(
                                      (name) =>
                                        !visibleEntries.some((entry) => entry.name === name),
                                    ),
                              );
                            }}
                          />
                        </Table.Th>
                        <Table.Th>{nameLabel}</Table.Th>
                        <Table.Th>ID</Table.Th>
                        <Table.Th w={150}>操作</Table.Th>
                      </Table.Tr>
                    </Table.Thead>
                    <Table.Tbody>
                      {visibleEntries.map((entry) => {
                        const rowKey = `${entry.name}:${entryValue(entry)}`;
                        const editing = editingName === entry.name;
                        return (
                          <Table.Tr key={rowKey}>
                            <Table.Td>
                              <Checkbox
                                aria-label={`选择 ${entry.name}`}
                                checked={selected.includes(entry.name)}
                                onChange={(event) => {
                                  const checked = event.currentTarget.checked;
                                  const shiftKey = (event.nativeEvent as MouseEvent).shiftKey;
                                  const anchor = selectionAnchor.current;
                                  const anchorIndex = anchor
                                    ? visibleEntries.findIndex((item) => item.name === anchor)
                                    : -1;
                                  const currentIndex = visibleEntries.findIndex(
                                    (item) => item.name === entry.name,
                                  );
                                  if (shiftKey && anchorIndex >= 0 && currentIndex >= 0) {
                                    const start = Math.min(anchorIndex, currentIndex);
                                    const end = Math.max(anchorIndex, currentIndex);
                                    const range = visibleEntries
                                      .slice(start, end + 1)
                                      .map((item) => item.name);
                                    setSelected((current) =>
                                      checked
                                        ? [...new Set([...current, ...range])]
                                        : current.filter((name) => !range.includes(name)),
                                    );
                                  } else {
                                    selectionAnchor.current = entry.name;
                                    setSelected((current) =>
                                      checked
                                        ? [...new Set([...current, entry.name])]
                                        : current.filter((name) => name !== entry.name),
                                    );
                                  }
                                }}
                              />
                            </Table.Td>
                            {editing ? (
                              <>
                                <Table.Td>
                                  <TextInput
                                    size="xs"
                                    value={editName}
                                    onChange={(event) => setEditName(event.currentTarget.value)}
                                  />
                                </Table.Td>
                                <Table.Td>
                                  <TextInput
                                    size="xs"
                                    value={editingIds}
                                    onChange={(event) => setEditingIds(event.currentTarget.value)}
                                  />
                                </Table.Td>
                                <Table.Td>
                                  <Group gap="xs" wrap="nowrap">
                                    <Button
                                      size="xs"
                                      loading={saveEdit.isPending}
                                      onClick={() => saveEdit.mutate()}
                                    >
                                      保存
                                    </Button>
                                    <Button
                                      size="xs"
                                      variant="default"
                                      onClick={() => {
                                        setEditingName(null);
                                        setEditName("");
                                        setEditingIds("");
                                      }}
                                    >
                                      取消
                                    </Button>
                                  </Group>
                                </Table.Td>
                              </>
                            ) : (
                              <>
                                <Table.Td>{entry.name}</Table.Td>
                                <Table.Td>{entryValue(entry)}</Table.Td>
                                <Table.Td>
                                  <Group gap="xs" wrap="nowrap">
                                    <Button
                                      size="xs"
                                      variant="light"
                                      onClick={() => {
                                        setEditingName(entry.name);
                                        setEditName(entry.name);
                                        setEditingIds(entryValue(entry));
                                      }}
                                    >
                                      编辑
                                    </Button>
                                    <Button
                                      size="xs"
                                      color="red"
                                      variant="subtle"
                                      onClick={() => void remove(entry)}
                                    >
                                      删除
                                    </Button>
                                  </Group>
                                </Table.Td>
                              </>
                            )}
                          </Table.Tr>
                        );
                      })}
                    </Table.Tbody>
                  </Table>
                </Table.ScrollContainer>
              )}
              <Group justify="space-between">
                <Text size="sm">
                  每页 30 条；当前第 {page} / {pageCount} 页
                </Text>
                <Pagination
                  total={pageCount}
                  value={page}
                  onChange={(nextPage) => {
                    setPage(nextPage);
                    selectionAnchor.current = null;
                  }}
                />
              </Group>
            </Stack>
          </Paper>
        </Tabs.Panel>
        <Tabs.Panel value="conflicts" pt="md">
          <Paper p="md" withBorder>
            <Stack gap="sm">
              <Group justify="space-between">
                <Title order={4}>映射冲突复查（{conflictCount} 条）</Title>
                <Button
                  size="xs"
                  color="red"
                  variant="subtle"
                  disabled={!conflicts.length}
                  onClick={() => {
                    void request(`${apiBase}/${kind}/conflicts/clear`, { method: "POST" })
                      .then(() => {
                        qc.setQueryData(conflictsQueryKey, []);
                        setConflictDrafts({});
                      })
                      .catch((error) => setMessage(`清空冲突列表失败：${errorText(error)}`));
                  }}
                >
                  清空冲突列表
                </Button>
              </Group>
              <TextInput
                placeholder={`精确搜索${nameLabel}或 ID`}
                value={conflictSearch}
                onChange={(event) => {
                  setConflictSearch(event.currentTarget.value);
                  setConflictPage(1);
                }}
              />
              <Text size="sm" c="dimmed">
                {actorMode
                  ? "演员映射只有同名不同 ID 或同 ID 不同名时才进入冲突复查；姓名与 ID 完全相同视为重复。可修改需要保留的一侧后保存，另一侧可单独删除。"
                  : "同名 TAG 记录进入冲突复查，可修改需要保留的一侧后保存，另一侧可单独删除。"}
              </Text>
              {visibleConflicts.length === 0 ? (
                <Text c="dimmed" size="sm">
                  暂无待复查冲突
                </Text>
              ) : (
                visibleConflicts.map((item) => (
                  <Paper key={item.group_id} p="sm" withBorder>
                    <Stack gap="sm">
                      <Text fw={700}>
                        冲突组 #{item.group_id} · {item.reason === "id" ? "ID" : nameLabel}重复
                      </Text>
                      {(["old", "new"] as const).map((side) => {
                        const entry = item[side];
                        if (!entry) return null;
                        const key = `${item.group_id}:${side}`;
                        const current = conflictDrafts[key] ?? entry;
                        return (
                          <Paper key={side} p="sm" withBorder>
                            <Stack gap="xs">
                              <Text fw={600}>{side === "old" ? "原有映射" : "导入映射"}</Text>
                              <div
                                style={{
                                  display: "grid",
                                  gridTemplateColumns: "minmax(0, 1fr) minmax(0, 1fr)",
                                  gap: 8,
                                }}
                              >
                                <TextInput
                                  size="sm"
                                  label={nameLabel}
                                  value={current.name}
                                  onChange={(event) =>
                                    updateConflictDraft(item.group_id, side, {
                                      ...current,
                                      name: event.currentTarget.value,
                                    } as Entry)
                                  }
                                />
                                <TextInput
                                  size="sm"
                                  label="ID"
                                  value={entryValue(current)}
                                  onChange={(event) =>
                                    updateConflictDraft(
                                      item.group_id,
                                      side,
                                      entryPayload(kind, current.name, event.currentTarget.value),
                                    )
                                  }
                                />
                              </div>
                              <Group justify="flex-end">
                                <Button
                                  size="xs"
                                  onClick={() => void saveConflict(item.group_id, side, current)}
                                >
                                  保存并加入映射
                                </Button>
                                <Button
                                  size="xs"
                                  color="red"
                                  variant="light"
                                  onClick={() => void deleteConflict(item.group_id, side)}
                                >
                                  删除此项
                                </Button>
                              </Group>
                            </Stack>
                          </Paper>
                        );
                      })}
                    </Stack>
                  </Paper>
                ))
              )}
              <Group justify="space-between">
                <Text size="xs" c="dimmed">
                  共 {filteredConflicts.length} 组冲突
                </Text>
                <Pagination
                  size="sm"
                  total={conflictPageCount}
                  value={conflictPage}
                  onChange={setConflictPage}
                />
              </Group>
            </Stack>
          </Paper>
        </Tabs.Panel>
      </Tabs>
    </Stack>
  );
}
