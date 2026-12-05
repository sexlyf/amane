import {
  ActionIcon,
  Alert,
  Badge,
  Box,
  Button,
  Group,
  Modal,
  Pagination,
  Paper,
  SegmentedControl,
  Stack,
  Text,
  TextInput,
  Tooltip,
} from "@mantine/core";
import { useElementSize } from "@mantine/hooks";
import { IconEdit, IconFolderPlus, IconPlayerPlay, IconTrash } from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { notifications } from "@mantine/notifications";
import { APP_SHELL_MAIN_HEIGHT } from "@/components/layout/app-shell-metrics";
import { FileBrowser } from "@/components/path-picker/file-browser";
import { PathPicker } from "@/components/path-picker/path-picker";
import { apiFetch } from "@/lib/api-token";
import { confirm } from "@/lib/confirm";

export const Route = createFileRoute("/strm-sync-tasks")({
  component: StrmSyncTasksPage,
});

type ExecutionMode = "manual" | "auto";
type TaskStatus = "idle" | "queued" | "running" | "failed";

interface StrmSyncTask {
  id: string;
  name: string;
  source_paths: string[];
  target_path: string;
  quiet_time: string;
  mode: ExecutionMode;
  auto_enabled: boolean;
  last_file_timestamp: string | null;
  error: string | null;
  error_code?: string | null;
  error_params?: Record<string, string>;
  status: TaskStatus;
}

interface TaskForm {
  name: string;
  sourcePaths: string[];
  targetPath: string;
  quietTime: string;
  mode: ExecutionMode;
}

const EMPTY_TASKS: StrmSyncTask[] = [];

const QUERY_KEY = ["strm-sync-tasks"] as const;
const EMPTY_FORM: TaskForm = {
  name: "",
  sourcePaths: [],
  targetPath: "",
  quietTime: "",
  mode: "manual",
};
const CARD_HEIGHT = 78;
const CARD_GAP = 8;

class StrmSyncApiError extends Error {
  detail: unknown;

  constructor(detail: unknown, fallback: string) {
    super(fallback);
    this.detail = detail;
  }
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(url, init);
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    throw new StrmSyncApiError(body?.detail, response.statusText);
  }
  if (response.status === 204 || response.status === 202) return undefined as T;
  return (await response.json()) as T;
}

function pathSummary(path: string): string {
  const normalized = path.replace(/\\/g, "/");
  const parts = normalized.split("/").filter(Boolean);
  if (parts.length === 0) return path;
  if (/^[a-z]:$/i.test(parts[0])) {
    return parts.length > 1 ? `${parts[0]}\\${parts[1]}` : parts[0];
  }
  if (normalized.startsWith("/"))
    return parts.length > 1 ? `/${parts[0]}/${parts[1]}` : `/${parts[0]}`;
  return parts.slice(0, 2).join("\\");
}

function formatFileTimestamp(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  const parts = new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "numeric",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(date);
  const part = (type: Intl.DateTimeFormatPartTypes) =>
    parts.find((item) => item.type === type)?.value ?? "";
  return `${part("year")}/${part("month")}/${part("day")} ${part("hour")}:${part("minute")}`;
}

function Field({ label, value, title }: { label: string; value: string; title?: string }) {
  return (
    <Stack gap={2} style={{ minWidth: 0 }}>
      <Text size="xs" c="dimmed" lineClamp={1}>
        {label}
      </Text>
      <Tooltip label={title ?? value} disabled={!title && !value} multiline maw={520}>
        <Text size="sm" lineClamp={1} style={{ minWidth: 0 }}>
          {value || "—"}
        </Text>
      </Tooltip>
    </Stack>
  );
}

function TaskCard({
  task,
  onToggleAuto,
  onRun,
  onEdit,
  onDelete,
  busy,
}: {
  task: StrmSyncTask;
  onToggleAuto: () => void;
  onRun: () => void;
  onEdit: () => void;
  onDelete: () => void;
  busy: boolean;
}) {
  const { t } = useTranslation("common");
  const firstSource = task.source_paths[0] ?? "";
  const sourceValue = firstSource
    ? pathSummary(firstSource) +
      (task.source_paths.length > 1 ? ` +${task.source_paths.length - 1}` : "")
    : "—";
  const statusLabel =
    task.status === "queued"
      ? t("strmSync.queued")
      : task.status === "running"
        ? t("strmSync.running")
        : null;
  const errorMessage = (() => {
    if (!task.error_code) return task.error;
    const options = {
      ...task.error_params,
      defaultValue: task.error ?? t("strmSync.errors.unknown"),
    };
    switch (task.error_code) {
      case "quiet_time_invalid":
        return t("strmSync.errors.quiet_time_invalid", options);
      case "quiet_time_non_positive":
        return t("strmSync.errors.quiet_time_non_positive", options);
      case "source_read_failed":
        return t("strmSync.errors.source_read_failed", options);
      case "target_directory_unavailable":
        return t("strmSync.errors.target_directory_unavailable", options);
      case "source_file_missing":
        return t("strmSync.errors.source_file_missing", options);
      case "duplicate_destination":
        return t("strmSync.errors.duplicate_destination", options);
      case "file_copy_failed":
        return t("strmSync.errors.file_copy_failed", options);
      case "source_directory_unavailable":
        return t("strmSync.errors.source_directory_unavailable", options);
      case "watch_start_failed":
        return t("strmSync.errors.watch_start_failed", options);
      case "unexpected_failure":
        return t("strmSync.errors.unexpected_failure", options);
      case "directory_validation_failed":
        return t("strmSync.errors.directory_validation_failed", options);
      case "validation_failed":
        return t("strmSync.errors.validation_failed", options);
      case "request_failed":
        return t("strmSync.errors.request_failed", options);
      case "legacy_failure":
        return t("strmSync.errors.legacy_failure", options);
      case "service_unavailable":
        return t("strmSync.errors.service_unavailable", options);
      case "task_not_found":
        return t("strmSync.errors.task_not_found", options);
      default:
        return t("strmSync.errors.unknown");
    }
  })();

  return (
    <Paper
      withBorder
      radius="md"
      px="sm"
      py="xs"
      style={{ minHeight: CARD_HEIGHT, display: "flex", alignItems: "center" }}
    >
      <Box
        style={{
          display: "grid",
          gridTemplateColumns:
            "minmax(135px, 1.15fr) minmax(120px, 1fr) minmax(120px, 1fr) minmax(145px, 1fr) minmax(76px, 0.55fr) auto",
          alignItems: "center",
          gap: 12,
          width: "100%",
          minWidth: 980,
        }}
      >
        <Stack gap={4} style={{ minWidth: 0 }}>
          <Group gap={6} wrap="nowrap">
            <Text fw={600} size="sm" lineClamp={1} title={task.name}>
              {task.name}
            </Text>
            <Badge size="xs" variant="light" color={task.mode === "auto" ? "blue" : "gray"}>
              {t(task.mode === "auto" ? "strmSync.auto" : "strmSync.manual")}
            </Badge>
          </Group>
          <Group gap={5} wrap="nowrap">
            {statusLabel && (
              <Badge
                size="xs"
                variant="light"
                color={task.status === "running" ? "blue" : "yellow"}
              >
                {statusLabel}
              </Badge>
            )}
          </Group>
        </Stack>

        <Field
          label={t("strmSync.sourceDirectory")}
          value={sourceValue}
          title={task.source_paths.join("\n")}
        />
        <Field
          label={t("strmSync.targetDirectory")}
          value={pathSummary(task.target_path)}
          title={task.target_path}
        />
        <Field
          label={t("strmSync.lastScan")}
          value={formatFileTimestamp(task.last_file_timestamp)}
        />
        <Field label={t("strmSync.quietTime")} value={task.quiet_time} />

        <Group gap={4} wrap="nowrap" justify="center" align="center">
          <Tooltip label={task.auto_enabled ? t("strmSync.disableAuto") : t("strmSync.enableAuto")}>
            <Button
              size="xs"
              color={task.auto_enabled ? "teal" : "gray"}
              variant={task.auto_enabled ? "light" : "outline"}
              disabled={task.mode !== "auto" || busy}
              onClick={onToggleAuto}
            >
              {task.auto_enabled ? t("strmSync.enabled") : t("strmSync.disabled")}
            </Button>
          </Tooltip>
          <Tooltip label={t("strmSync.runNow")}>
            <ActionIcon
              variant="subtle"
              color="blue"
              size="lg"
              onClick={onRun}
              disabled={busy}
              aria-label={t("strmSync.runNow")}
            >
              <IconPlayerPlay size={17} />
            </ActionIcon>
          </Tooltip>
          <Tooltip label={t("actions.edit")}>
            <ActionIcon
              variant="subtle"
              color="gray"
              size="lg"
              onClick={onEdit}
              disabled={busy}
              aria-label={t("actions.edit")}
            >
              <IconEdit size={17} />
            </ActionIcon>
          </Tooltip>
          <Tooltip label={t("actions.delete")}>
            <ActionIcon
              variant="subtle"
              color="red"
              size="lg"
              onClick={onDelete}
              disabled={busy}
              aria-label={t("actions.delete")}
            >
              <IconTrash size={17} />
            </ActionIcon>
          </Tooltip>
        </Group>
        {errorMessage && (
          <Text
            size="sm"
            c="red"
            style={{ gridColumn: "1 / -1", whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}
          >
            {errorMessage}
          </Text>
        )}
      </Box>
    </Paper>
  );
}

function StrmSyncTasksPage() {
  const { t } = useTranslation(["common"]);
  const queryClient = useQueryClient();
  const apiErrorMessage = (err: unknown, fallback: string): string => {
    if (err instanceof StrmSyncApiError) {
      const detail = err.detail;
      if (detail && typeof detail === "object" && !Array.isArray(detail)) {
        const value = detail as { code?: unknown; params?: Record<string, string> };
        if (typeof value.code === "string") {
          const options = { ...value.params, defaultValue: fallback };
          switch (value.code) {
            case "quiet_time_invalid":
              return t("strmSync.errors.quiet_time_invalid", options);
            case "quiet_time_non_positive":
              return t("strmSync.errors.quiet_time_non_positive", options);
            case "source_read_failed":
              return t("strmSync.errors.source_read_failed", options);
            case "target_directory_unavailable":
              return t("strmSync.errors.target_directory_unavailable", options);
            case "source_file_missing":
              return t("strmSync.errors.source_file_missing", options);
            case "duplicate_destination":
              return t("strmSync.errors.duplicate_destination", options);
            case "file_copy_failed":
              return t("strmSync.errors.file_copy_failed", options);
            case "source_directory_unavailable":
              return t("strmSync.errors.source_directory_unavailable", options);
            case "watch_start_failed":
              return t("strmSync.errors.watch_start_failed", options);
            case "unexpected_failure":
              return t("strmSync.errors.unexpected_failure", options);
            case "directory_validation_failed":
              return t("strmSync.errors.directory_validation_failed", options);
            case "validation_failed":
              return t("strmSync.errors.validation_failed", options);
            case "request_failed":
              return t("strmSync.errors.request_failed", options);
            case "service_unavailable":
              return t("strmSync.errors.service_unavailable", options);
            case "task_not_found":
              return t("strmSync.errors.task_not_found", options);
            default:
              return t("strmSync.errors.unknown");
          }
        }
      }
      if (Array.isArray(detail)) return t("strmSync.errors.validation_failed");
      if (typeof detail === "string") return t("strmSync.errors.request_failed");
    }
    if (err instanceof Error) return t("strmSync.errors.request_failed");
    return fallback;
  };
  const { ref, height } = useElementSize();
  const [form, setForm] = useState<TaskForm>(EMPTY_FORM);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [sourcePickerOpen, setSourcePickerOpen] = useState(false);
  const [page, setPage] = useState(1);

  const { data, isLoading, isError, error } = useQuery({
    queryKey: QUERY_KEY,
    queryFn: () => requestJson<{ items: StrmSyncTask[] }>("/api/strm-sync/tasks"),
    refetchInterval: 1000,
  });
  const tasks = data?.items ?? EMPTY_TASKS;
  const perPage = Math.max(1, Math.floor(((height || 400) + CARD_GAP) / (CARD_HEIGHT + CARD_GAP)));
  const pageCount = Math.max(1, Math.ceil(tasks.length / perPage));
  const currentPage = Math.min(page, pageCount);
  const visibleTasks = useMemo(
    () => tasks.slice((currentPage - 1) * perPage, currentPage * perPage),
    [tasks, currentPage, perPage],
  );

  const invalidate = () => void queryClient.invalidateQueries({ queryKey: QUERY_KEY });
  const createMutation = useMutation({
    mutationFn: (
      body: Omit<TaskForm, "sourcePaths" | "targetPath" | "quietTime"> & {
        source_paths: string[];
        target_path: string;
        quiet_time: string;
      },
    ) =>
      requestJson<StrmSyncTask>("/api/strm-sync/tasks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      setFormOpen(false);
      setPage(Math.ceil((tasks.length + 1) / perPage));
      invalidate();
      notifications.show({ color: "blue", message: t("strmSync.taskSaved") });
    },
    onError: (err) =>
      notifications.show({
        color: "red",
        message: apiErrorMessage(err, t("strmSync.operationFailed")),
      }),
  });
  const updateMutation = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Record<string, unknown> }) =>
      requestJson<StrmSyncTask>(`/api/strm-sync/tasks/${id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      setFormOpen(false);
      invalidate();
      notifications.show({ color: "blue", message: t("strmSync.taskSaved") });
    },
    onError: (err) =>
      notifications.show({
        color: "red",
        message: apiErrorMessage(err, t("strmSync.operationFailed")),
      }),
  });
  const toggleMutation = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) =>
      requestJson<StrmSyncTask>(`/api/strm-sync/tasks/${id}/auto`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled }),
      }),
    onSuccess: invalidate,
    onError: (err) =>
      notifications.show({
        color: "red",
        message: apiErrorMessage(err, t("strmSync.operationFailed")),
      }),
  });
  const runMutation = useMutation({
    mutationFn: (id: string) =>
      requestJson<void>(`/api/strm-sync/tasks/${id}/run`, { method: "POST" }),
    onSuccess: invalidate,
    onError: (err) =>
      notifications.show({
        color: "red",
        message: apiErrorMessage(err, t("strmSync.operationFailed")),
      }),
  });
  const deleteMutation = useMutation({
    mutationFn: (id: string) =>
      requestJson<void>(`/api/strm-sync/tasks/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      invalidate();
      notifications.show({ color: "blue", message: t("strmSync.taskDeleted") });
    },
    onError: (err) =>
      notifications.show({
        color: "red",
        message: apiErrorMessage(err, t("strmSync.operationFailed")),
      }),
  });

  const busy =
    createMutation.isPending ||
    updateMutation.isPending ||
    toggleMutation.isPending ||
    runMutation.isPending ||
    deleteMutation.isPending;
  const updateForm = <K extends keyof TaskForm>(key: K, value: TaskForm[K]) => {
    setForm((current) => ({ ...current, [key]: value }));
  };
  const openCreate = () => {
    setEditingId(null);
    setForm(EMPTY_FORM);
    setFormOpen(true);
  };
  const openEdit = (task: StrmSyncTask) => {
    setEditingId(task.id);
    setForm({
      name: task.name,
      sourcePaths: [...task.source_paths],
      targetPath: task.target_path,
      quietTime: task.quiet_time,
      mode: task.mode,
    });
    setFormOpen(true);
  };
  const saveTask = () => {
    const name = form.name.trim();
    if (
      !name ||
      form.sourcePaths.length === 0 ||
      !form.targetPath.trim() ||
      !form.quietTime.trim()
    ) {
      notifications.show({ color: "red", message: t("strmSync.requiredFields") });
      return;
    }
    if (form.quietTime.trim().length < 2) {
      notifications.show({ color: "red", message: t("strmSync.quietTimeTooShort") });
      return;
    }
    const body = {
      name,
      source_paths: [...form.sourcePaths],
      target_path: form.targetPath.trim(),
      quiet_time: form.quietTime.trim(),
      mode: form.mode,
    };
    if (editingId) updateMutation.mutate({ id: editingId, body });
    else createMutation.mutate(body);
  };

  const deleteTask = async (task: StrmSyncTask) => {
    const ok = await confirm({
      title: t("strmSync.deleteTask"),
      message: t("strmSync.deleteConfirm", { name: task.name }),
      confirmLabel: t("actions.delete"),
    });
    if (ok) deleteMutation.mutate(task.id);
  };

  return (
    <Stack gap="sm" style={{ minHeight: 0 }}>
      <Group justify="space-between" align="center">
        <Text fw={700} size="xl">
          {t("strmSync.title")}
        </Text>
        <Button leftSection={<IconFolderPlus size={16} />} onClick={openCreate}>
          {t("strmSync.addTask")}
        </Button>
      </Group>

      {isError && (
        <Alert color="red" title={t("strmSync.loadFailed")}>
          {apiErrorMessage(error, t("strmSync.operationFailed"))}
        </Alert>
      )}

      {tasks.length === 0 && !isLoading ? (
        <Paper withBorder radius="md" p="xl">
          <Stack align="center" gap="xs">
            <IconFolderPlus size={32} stroke={1.4} color="var(--mantine-color-dimmed)" />
            <Text fw={500}>{t("strmSync.emptyTitle")}</Text>
            <Text size="sm" c="dimmed" ta="center">
              {t("strmSync.emptyDescription")}
            </Text>
          </Stack>
        </Paper>
      ) : (
        <>
          <Box
            ref={ref}
            style={{
              height: `calc(${APP_SHELL_MAIN_HEIGHT} - 150px)`,
              minHeight: 140,
              overflowX: "auto",
              overflowY: "auto",
            }}
          >
            <Stack gap={CARD_GAP}>
              {visibleTasks.map((task) => (
                <TaskCard
                  key={task.id}
                  task={task}
                  busy={busy}
                  onToggleAuto={() =>
                    toggleMutation.mutate({ id: task.id, enabled: !task.auto_enabled })
                  }
                  onRun={() => runMutation.mutate(task.id)}
                  onEdit={() => openEdit(task)}
                  onDelete={() => void deleteTask(task)}
                />
              ))}
            </Stack>
          </Box>
          {tasks.length > 0 && (
            <Group justify="center" align="center">
              <Text size="xs" c="dimmed">
                {t("strmSync.pageInfo", { page: currentPage, pageCount })}
              </Text>
              <Pagination value={currentPage} onChange={setPage} total={pageCount} size="sm" />
            </Group>
          )}
        </>
      )}

      <Modal
        opened={formOpen}
        onClose={() => setFormOpen(false)}
        title={editingId ? t("strmSync.editTask") : t("strmSync.addTask")}
        size="xl"
        centered
      >
        <Stack gap="md">
          <TextInput
            label={t("strmSync.taskName")}
            value={form.name}
            onChange={(event) => updateForm("name", event.currentTarget.value)}
            required
          />
          <Stack gap="xs">
            <Group justify="space-between">
              <Text size="sm" fw={500}>
                {t("strmSync.sourceDirectory")}
              </Text>
              <Button
                size="xs"
                variant="light"
                leftSection={<IconFolderPlus size={15} />}
                onClick={() => setSourcePickerOpen(true)}
              >
                {t("strmSync.addSourceDirectory")}
              </Button>
            </Group>
            {form.sourcePaths.length === 0 ? (
              <Text size="sm" c="dimmed">
                {t("strmSync.noSourceDirectory")}
              </Text>
            ) : (
              <Stack gap={6}>
                {form.sourcePaths.map((path, index) => (
                  <Group key={index} wrap="nowrap" gap="xs">
                    <TextInput value={path} readOnly style={{ flex: 1, minWidth: 0 }} />
                    <Tooltip label={t("actions.remove")}>
                      <ActionIcon
                        color="red"
                        variant="subtle"
                        onClick={() =>
                          updateForm(
                            "sourcePaths",
                            form.sourcePaths.filter((_, i) => i !== index),
                          )
                        }
                        aria-label={t("actions.remove")}
                      >
                        <IconTrash size={16} />
                      </ActionIcon>
                    </Tooltip>
                  </Group>
                ))}
              </Stack>
            )}
          </Stack>
          <PathPicker
            value={form.targetPath}
            onChange={(value) => updateForm("targetPath", value)}
            label={t("strmSync.targetDirectory")}
            pathType="directory"
            placeholder={t("strmSync.chooseTargetDirectory")}
          />
          <TextInput
            label={t("strmSync.quietTime")}
            description={t("strmSync.quietTimeDescription")}
            placeholder={t("strmSync.quietTimePlaceholder")}
            value={form.quietTime}
            onChange={(event) => updateForm("quietTime", event.currentTarget.value)}
            required
          />
          <Box>
            <Text size="sm" fw={500} mb={6}>
              {t("strmSync.executionMode")}
            </Text>
            <SegmentedControl
              fullWidth
              value={form.mode}
              onChange={(value) => updateForm("mode", value === "auto" ? "auto" : "manual")}
              data={[
                { label: t("strmSync.manual"), value: "manual" },
                { label: t("strmSync.auto"), value: "auto" },
              ]}
            />
          </Box>
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setFormOpen(false)}>
              {t("actions.cancel")}
            </Button>
            <Button
              onClick={saveTask}
              loading={createMutation.isPending || updateMutation.isPending}
            >
              {t("actions.save")}
            </Button>
          </Group>
        </Stack>
      </Modal>

      <Modal
        opened={sourcePickerOpen}
        onClose={() => setSourcePickerOpen(false)}
        title={t("strmSync.chooseSourceDirectories")}
        size="90vw"
        styles={{ content: { maxWidth: 1280 } }}
        centered
      >
        {sourcePickerOpen && (
          <FileBrowser
            initialPath="__roots__"
            selectionType="directory"
            showPathInput
            onSelect={(paths) => {
              if (paths[0]) updateForm("sourcePaths", [...form.sourcePaths, paths[0]]);
              setSourcePickerOpen(false);
            }}
          />
        )}
        <Group justify="flex-end" mt="md">
          <Button variant="subtle" onClick={() => setSourcePickerOpen(false)}>
            {t("actions.cancel")}
          </Button>
        </Group>
      </Modal>
    </Stack>
  );
}
