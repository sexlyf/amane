import {
  ActionIcon,
  Alert,
  Badge,
  Box,
  Button,
  Divider,
  Group,
  Modal,
  Paper,
  SegmentedControl,
  Stack,
  Text,
  TextInput,
  Tooltip,
} from "@mantine/core";
import {
  IconAlertCircle,
  IconEdit,
  IconFolderPlus,
  IconPlayerPlay,
  IconTrash,
} from "@tabler/icons-react";
import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { notifications } from "@mantine/notifications";
import { FileBrowser } from "@/components/path-picker/file-browser";
import { PathPicker } from "@/components/path-picker/path-picker";

export const Route = createFileRoute("/strm-sync-tasks")({
  component: StrmSyncTasksPage,
});

type ExecutionMode = "manual" | "auto";

interface StrmSyncTask {
  id: string;
  name: string;
  sourcePaths: string[];
  targetPath: string;
  quietTime: string;
  mode: ExecutionMode;
  autoEnabled: boolean;
  lastFileTimestamp: string | null;
  error: string | null;
}

interface TaskForm {
  name: string;
  sourcePaths: string[];
  targetPath: string;
  quietTime: string;
  mode: ExecutionMode;
}

const EMPTY_FORM: TaskForm = {
  name: "",
  sourcePaths: [],
  targetPath: "",
  quietTime: "",
  mode: "manual",
};

function TaskField({ label, value, title }: { label: string; value: string; title?: string }) {
  return (
    <Box style={{ minWidth: 0, flex: "1 1 180px" }}>
      <Text size="xs" c="dimmed" mb={4}>
        {label}
      </Text>
      <Text size="sm" lineClamp={1} title={title ?? value} style={{ overflowWrap: "anywhere" }}>
        {value || "—"}
      </Text>
    </Box>
  );
}

function TaskCard({
  task,
  onToggleAuto,
  onRun,
  onEdit,
  onDelete,
}: {
  task: StrmSyncTask;
  onToggleAuto: () => void;
  onRun: () => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const { t } = useTranslation("common");
  const sourceSummary =
    task.sourcePaths.length > 1
      ? task.sourcePaths[0] + " +" + (task.sourcePaths.length - 1)
      : task.sourcePaths[0] ?? "—";
  const lastScan = task.lastFileTimestamp
    ? new Date(task.lastFileTimestamp).toLocaleString()
    : "—";

  return (
    <Paper withBorder radius="md" p="md">
      <Stack gap="sm">
        <Group align="flex-start" justify="space-between" wrap="nowrap" gap="md">
          <Stack gap={4} style={{ minWidth: 0, flex: 1 }}>
            <Group gap="xs" wrap="wrap">
              <Text fw={600} size="sm">
                {task.name}
              </Text>
              <Badge variant="light" color={task.mode === "auto" ? "blue" : "gray"}>
                {t(task.mode === "auto" ? "strmSync.auto" : "strmSync.manual")}
              </Badge>
            </Group>
            <Group align="flex-start" gap="lg" wrap="wrap">
              <TaskField
                label={t("strmSync.sourceDirectory")}
                value={sourceSummary}
                title={task.sourcePaths.join("\n")}
              />
              <TaskField label={t("strmSync.targetDirectory")} value={task.targetPath} />
              <TaskField label={t("strmSync.lastScan")} value={lastScan} />
              <TaskField label={t("strmSync.quietTime")} value={task.quietTime} />
            </Group>
          </Stack>
          <Group gap={4} wrap="nowrap">
            <Tooltip label={task.autoEnabled ? t("strmSync.disableAuto") : t("strmSync.enableAuto")}>
              <Button
                size="xs"
                color={task.autoEnabled ? "teal" : "gray"}
                variant={task.autoEnabled ? "light" : "outline"}
                onClick={onToggleAuto}
              >
                {task.autoEnabled ? t("strmSync.enabled") : t("strmSync.disabled")}
              </Button>
            </Tooltip>
            <Tooltip label={t("strmSync.runNow")}>
              <ActionIcon variant="subtle" color="blue" size="lg" onClick={onRun} aria-label={t("strmSync.runNow")}>
                <IconPlayerPlay size={17} />
              </ActionIcon>
            </Tooltip>
            <Tooltip label={t("common:actions.edit")}>
              <ActionIcon variant="subtle" color="gray" size="lg" onClick={onEdit} aria-label={t("common:actions.edit")}>
                <IconEdit size={17} />
              </ActionIcon>
            </Tooltip>
            <Tooltip label={t("common:actions.delete")}>
              <ActionIcon variant="subtle" color="red" size="lg" onClick={onDelete} aria-label={t("common:actions.delete")}>
                <IconTrash size={17} />
              </ActionIcon>
            </Tooltip>
          </Group>
        </Group>
        {task.error && (
          <Alert color="red" variant="light" icon={<IconAlertCircle size={16} />} py="xs">
            <Text size="sm">{task.error}</Text>
          </Alert>
        )}
      </Stack>
    </Paper>
  );
}

function StrmSyncTasksPage() {
  const { t } = useTranslation(["common"]);
  const [tasks, setTasks] = useState<StrmSyncTask[]>([]);
  const [form, setForm] = useState<TaskForm>(EMPTY_FORM);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [sourcePickerOpen, setSourcePickerOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<StrmSyncTask | null>(null);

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
      sourcePaths: [...task.sourcePaths],
      targetPath: task.targetPath,
      quietTime: task.quietTime,
      mode: task.mode,
    });
    setFormOpen(true);
  };

  const saveTask = () => {
    if (!form.name.trim() || form.sourcePaths.length === 0 || !form.targetPath.trim() || !form.quietTime.trim()) {
      notifications.show({ color: "red", message: t("strmSync.requiredFields") });
      return;
    }

    if (editingId) {
      setTasks((current) =>
        current.map((task) =>
          task.id === editingId
            ? { ...task, ...form, name: form.name.trim(), sourcePaths: [...form.sourcePaths] }
            : task,
        ),
      );
    } else {
      setTasks((current) => [
        ...current,
        {
          id: String(Date.now()),
          ...form,
          name: form.name.trim(),
          sourcePaths: [...form.sourcePaths],
          autoEnabled: true,
          lastFileTimestamp: null,
          error: null,
        },
      ]);
    }
    setFormOpen(false);
  };

  const confirmDelete = () => {
    if (!deleteTarget) return;
    setTasks((current) => current.filter((task) => task.id !== deleteTarget.id));
    setDeleteTarget(null);
  };

  return (
    <Stack gap="md">
      <Group justify="space-between" align="center">
        <Box>
          <Text fw={700} size="xl">
            {t("strmSync.title")}
          </Text>
          <Text size="xs" c="dimmed" mt={4}>
            {t("strmSync.prototypeNote")}
          </Text>
        </Box>
        <Button leftSection={<IconFolderPlus size={16} />} onClick={openCreate}>
          {t("strmSync.addTask")}
        </Button>
      </Group>

      {tasks.length === 0 ? (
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
        <Stack gap="sm">
          {tasks.map((task) => (
            <TaskCard
              key={task.id}
              task={task}
              onToggleAuto={() =>
                setTasks((current) =>
                  current.map((item) =>
                    item.id === task.id ? { ...item, autoEnabled: !item.autoEnabled } : item,
                  ),
                )
              }
              onRun={() =>
                notifications.show({ color: "blue", message: t("strmSync.runNotConnected") })
              }
              onEdit={() => openEdit(task)}
              onDelete={() => setDeleteTarget(task)}
            />
          ))}
        </Stack>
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
                    <Tooltip label={t("common:actions.remove")}>
                      <ActionIcon
                        color="red"
                        variant="subtle"
                        onClick={() =>
                          updateForm(
                            "sourcePaths",
                            form.sourcePaths.filter((_, pathIndex) => pathIndex !== index),
                          )
                        }
                        aria-label={t("common:actions.remove")}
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
              {t("common:actions.cancel")}
            </Button>
            <Button onClick={saveTask}>{t("common:actions.save")}</Button>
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
            allowMultiple
            showPathInput
            onSelect={(paths) => {
              updateForm("sourcePaths", [...form.sourcePaths, ...paths]);
              setSourcePickerOpen(false);
            }}
          />
        )}
        <Group justify="flex-end" mt="md">
          <Button variant="subtle" onClick={() => setSourcePickerOpen(false)}>
            {t("common:actions.cancel")}
          </Button>
        </Group>
      </Modal>

      <Modal
        opened={deleteTarget != null}
        onClose={() => setDeleteTarget(null)}
        title={t("strmSync.deleteTask")}
        centered
        size="sm"
      >
        <Stack gap="md">
          <Text size="sm">{t("strmSync.deleteConfirm", { name: deleteTarget?.name ?? "" })}</Text>
          <Divider />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setDeleteTarget(null)}>
              {t("common:actions.cancel")}
            </Button>
            <Button color="red" onClick={confirmDelete}>
              {t("common:actions.delete")}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
