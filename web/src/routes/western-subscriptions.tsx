import {
  ActionIcon,
  Badge,
  Box,
  Button,
  Divider,
  Group,
  Modal,
  NumberInput,
  Paper,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
  Title,
  Tooltip,
} from "@mantine/core";
import {
  IconArrowLeft,
  IconEdit,
  IconPlayerPlay,
  IconPlus,
  IconSettings,
  IconTrash,
} from "@tabler/icons-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import { notifications } from "@mantine/notifications";
import { WesternUncollectedModule } from "./uncollected-scenes";
import { apiFetch } from "@/lib/api-token";

export const Route = createFileRoute("/western-subscriptions")({
  component: WesternSubscriptionsPage,
});

type Mode = "auto" | "manual";
type Task = {
  id: string;
  performer: string;
  studio: string;
  tag: string;
  date: string;
  mode: Mode;
  interval_hours: number | null;
  auto_enabled: boolean;
  last_success_at: string | null;
  last_added_count: number;
  total_count: number;
  error: string | null;
  status: "idle" | "queued" | "running" | "failed";
};
type FormState = {
  performer: string;
  studio: string;
  tag: string;
  date: string;
  mode: Mode;
  intervalValue: string;
  intervalUnit: "hours" | "days";
};
const EMPTY_FORM: FormState = {
  performer: "",
  studio: "",
  tag: "",
  date: "",
  mode: "auto",
  intervalValue: "1",
  intervalUnit: "days",
};
const TASKS_KEY = ["western-subscription-tasks"] as const;

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(url, init);
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    throw new Error(
      typeof body?.detail === "string" ? body.detail : response.statusText || "请求失败",
    );
  }
  if (response.status === 204 || response.status === 202) return undefined as T;
  return (await response.json()) as T;
}
function validDate(value: string): boolean {
  if (!/^\\d{4}-\\d{2}-\\d{2}$/.test(value)) return false;
  const parsed = new Date(value + "T00:00:00Z");
  return !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value;
}
function timeLabel(value: string | null): string {
  if (!value) return "暂无";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "暂无"
    : new Intl.DateTimeFormat("zh-CN", {
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hourCycle: "h23",
      }).format(date);
}
function TaskCard({
  task,
  toggle,
  run,
  edit,
  remove,
}: {
  task: Task;
  toggle: () => void;
  run: () => void;
  edit: () => void;
  remove: () => void;
}) {
  const busy = task.status === "queued" || task.status === "running";
  const frequency =
    task.mode === "auto" && task.interval_hours
      ? task.interval_hours % 24 === 0
        ? task.interval_hours / 24 + " 天"
        : task.interval_hours + " 小时"
      : "—";
  return (
    <Paper withBorder radius="md" p="md">
      <Stack gap="sm">
        <Group justify="space-between" align="center" wrap="nowrap">
          <Group gap={6}>
            <Text fw={700}>订阅任务</Text>
            <Badge color={task.mode === "auto" ? "blue" : "gray"} variant="light">
              {task.mode === "auto" ? "自动" : "手动"}
            </Badge>
          </Group>
          <Group gap={4} wrap="nowrap">
            <Tooltip label={task.auto_enabled ? "禁止自动执行" : "启动自动执行"}>
              <Button
                size="xs"
                color={task.auto_enabled ? "teal" : "gray"}
                variant={task.auto_enabled ? "light" : "outline"}
                disabled={task.mode !== "auto" || busy}
                onClick={toggle}
              >
                {task.auto_enabled ? "禁止" : "启动"}
              </Button>
            </Tooltip>
            <Tooltip label="立即执行">
              <ActionIcon
                variant="subtle"
                color="blue"
                disabled={busy}
                onClick={run}
                aria-label="立即执行"
              >
                <IconPlayerPlay size={17} />
              </ActionIcon>
            </Tooltip>
            <Tooltip label="编辑订阅">
              <ActionIcon variant="subtle" disabled={busy} onClick={edit} aria-label="编辑订阅">
                <IconEdit size={17} />
              </ActionIcon>
            </Tooltip>
            <Tooltip label="删除订阅">
              <ActionIcon
                variant="subtle"
                color="red"
                disabled={busy}
                onClick={remove}
                aria-label="删除订阅"
              >
                <IconTrash size={17} />
              </ActionIcon>
            </Tooltip>
          </Group>
        </Group>
        <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="sm">
          <Stack gap={2}>
            <Text size="xs" c="dimmed">
              演员
            </Text>
            <Text size="sm" lineClamp={1} title={task.performer}>
              {task.performer || "—"}
            </Text>
          </Stack>
          <Stack gap={2}>
            <Text size="xs" c="dimmed">
              制作商
            </Text>
            <Text size="sm" lineClamp={1} title={task.studio}>
              {task.studio || "—"}
            </Text>
          </Stack>
          <Stack gap={2}>
            <Text size="xs" c="dimmed">
              TAG
            </Text>
            <Text size="sm" lineClamp={1} title={task.tag}>
              {task.tag || "—"}
            </Text>
          </Stack>
        </SimpleGrid>
        <Divider />
        <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="sm">
          <Stack gap={2}>
            <Text size="xs" c="dimmed">
              配信日期条件
            </Text>
            <Text size="sm" ff="monospace">
              {">= " + task.date}
            </Text>
          </Stack>
          <Stack gap={2}>
            <Text size="xs" c="dimmed">
              更新频率
            </Text>
            <Text size="sm">{frequency}</Text>
          </Stack>
          <Stack gap={2}>
            <Text size="xs" c="dimmed">
              最近成功更新时间
            </Text>
            <Text size="sm">{timeLabel(task.last_success_at)}</Text>
          </Stack>
        </SimpleGrid>
        <Text size="sm">
          新增{" "}
          <Text component="span" fw={700} c="blue">
            {task.last_added_count}
          </Text>
          {" · "}总计{" "}
          <Text component="span" fw={700}>
            {task.total_count}
          </Text>
        </Text>
        {task.error && (
          <Text size="sm" c="red" style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
            {task.error}
          </Text>
        )}
      </Stack>
    </Paper>
  );
}

function WesternSubscriptionsPage() {
  const client = useQueryClient();
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [formOpen, setFormOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const tasksQuery = useQuery({
    queryKey: TASKS_KEY,
    queryFn: () => requestJson<{ items: Task[] }>("/api/western-subscriptions/tasks"),
    refetchInterval: 2000,
    refetchOnWindowFocus: "always",
  });
  const tasks = tasksQuery.data?.items ?? [];
  const invalidate = () => void client.invalidateQueries({ queryKey: TASKS_KEY });
  const saveMutation = useMutation({
    mutationFn: ({ id, body }: { id: string | null; body: Record<string, unknown> }) =>
      requestJson<Task>(
        id ? "/api/western-subscriptions/tasks/" + id : "/api/western-subscriptions/tasks",
        {
          method: id ? "PATCH" : "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
      ),
    onSuccess: () => {
      setFormOpen(false);
      setEditingId(null);
      setForm(EMPTY_FORM);
      invalidate();
      notifications.show({ color: "blue", message: "订阅已保存" });
    },
    onError: (error) => notifications.show({ color: "red", message: error.message }),
  });
  const toggleMutation = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) =>
      requestJson<Task>("/api/western-subscriptions/tasks/" + id + "/auto", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled }),
      }),
    onSuccess: invalidate,
    onError: (error) => notifications.show({ color: "red", message: error.message }),
  });
  const runMutation = useMutation({
    mutationFn: (id: string) =>
      requestJson<void>("/api/western-subscriptions/tasks/" + id + "/run", { method: "POST" }),
    onSuccess: invalidate,
    onError: (error) => notifications.show({ color: "red", message: error.message }),
  });
  const deleteMutation = useMutation({
    mutationFn: (id: string) =>
      requestJson<void>("/api/western-subscriptions/tasks/" + id, { method: "DELETE" }),
    onSuccess: invalidate,
    onError: (error) => notifications.show({ color: "red", message: error.message }),
  });

  function createForm() {
    setEditingId(null);
    setForm(EMPTY_FORM);
    setFormOpen(true);
  }
  function editForm(task: Task) {
    const hours = task.interval_hours ?? 24;
    setEditingId(task.id);
    setForm({
      performer: task.performer,
      studio: task.studio,
      tag: task.tag,
      date: task.date,
      mode: task.mode,
      intervalValue: String(hours % 24 === 0 ? hours / 24 : hours),
      intervalUnit: hours % 24 === 0 ? "days" : "hours",
    });
    setFormOpen(true);
  }
  function saveTask() {
    const date = form.date.trim();
    if (!validDate(date)) {
      notifications.show({ color: "red", message: "日期格式不正确，请使用 YYYY-MM-DD" });
      return;
    }
    if (!form.performer.trim() && !form.studio.trim() && !form.tag.trim()) {
      notifications.show({ color: "red", message: "演员、制作商或 TAG 至少填写一项" });
      return;
    }
    let hours: number | null = null;
    if (form.mode === "auto") {
      const amount = Number(form.intervalValue);
      if (!Number.isInteger(amount) || amount <= 0) {
        notifications.show({ color: "red", message: "更新频率必须是正整数" });
        return;
      }
      hours = amount * (form.intervalUnit === "days" ? 24 : 1);
      if (hours < 24 || hours > 744) {
        notifications.show({ color: "red", message: "更新频率范围为 24–744 小时（1–31 天）" });
        return;
      }
    }
    saveMutation.mutate({
      id: editingId,
      body: {
        performer: form.performer.trim(),
        studio: form.studio.trim(),
        tag: form.tag.trim(),
        date,
        mode: form.mode,
        interval_hours: hours,
      },
    });
  }
  function deleteTask(task: Task) {
    if (window.confirm("确定删除这个订阅任务吗？订阅作品名单不会自动删除。"))
      deleteMutation.mutate(task.id);
  }

  return (
    <Stack gap="md">
      <Group gap="sm" align="center">
        <ActionIcon
          variant="default"
          size="lg"
          onClick={() => setSettingsOpen(true)}
          aria-label="订阅设置"
          title="订阅设置"
        >
          <IconSettings size={18} />
        </ActionIcon>
        <Title order={2}>欧美订阅</Title>
      </Group>
      <WesternUncollectedModule
        isActive
        apiPrefix="/api/western-subscriptions/scenes"
        queryKeyPrefix="western-subscription-scenes"
        showBuilder={false}
        listTitle="未收录名单"
        removeLabel="从订阅名单移除"
      />
      <Modal
        fullScreen
        opened={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        title="订阅设置"
        transitionProps={{ transition: "fade", duration: 120 }}
      >
        <Stack gap="md">
          <Group justify="space-between" align="center">
            <Group gap="xs">
              <ActionIcon
                variant="default"
                onClick={() => setSettingsOpen(false)}
                aria-label="返回欧美订阅"
              >
                <IconArrowLeft size={18} />
              </ActionIcon>
              <Title order={3}>订阅任务</Title>
            </Group>
            <Button leftSection={<IconPlus size={16} />} onClick={createForm}>
              添加订阅
            </Button>
          </Group>
          {formOpen && (
            <Paper withBorder radius="md" p="md">
              <Stack gap="sm">
                <Group justify="space-between">
                  <Text fw={700}>{editingId ? "编辑订阅" : "添加订阅"}</Text>
                  <Button
                    variant="subtle"
                    color="gray"
                    size="xs"
                    onClick={() => setFormOpen(false)}
                  >
                    取消
                  </Button>
                </Group>
                <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="sm">
                  <TextInput
                    label="演员"
                    placeholder="输入 ThePornDB 演员名称"
                    value={form.performer}
                    onChange={(e) => setForm((v) => ({ ...v, performer: e.currentTarget.value }))}
                  />
                  <TextInput
                    label="制作商"
                    placeholder="输入 ThePornDB 制作商名称"
                    value={form.studio}
                    onChange={(e) => setForm((v) => ({ ...v, studio: e.currentTarget.value }))}
                  />
                  <TextInput
                    label="TAG"
                    placeholder="输入 ThePornDB TAG 名称"
                    value={form.tag}
                    onChange={(e) => setForm((v) => ({ ...v, tag: e.currentTarget.value }))}
                  />
                </SimpleGrid>
                <SimpleGrid cols={{ base: 1, sm: 2, md: 4 }} spacing="sm">
                  <TextInput
                    label="配信日期（固定 ≥）"
                    placeholder="YYYY-MM-DD"
                    value={form.date}
                    onChange={(e) => setForm((v) => ({ ...v, date: e.currentTarget.value }))}
                  />
                  <Stack gap={5}>
                    <Text size="sm" fw={500}>
                      模式
                    </Text>
                    <SegmentedControl
                      fullWidth
                      value={form.mode}
                      onChange={(value) => setForm((v) => ({ ...v, mode: value as Mode }))}
                      data={[
                        { label: "自动", value: "auto" },
                        { label: "手动", value: "manual" },
                      ]}
                    />
                  </Stack>
                  {form.mode === "auto" ? (
                    <>
                      <NumberInput
                        label="更新频率"
                        min={form.intervalUnit === "days" ? 1 : 24}
                        max={form.intervalUnit === "days" ? 31 : 744}
                        step={1}
                        allowDecimal={false}
                        value={form.intervalValue === "" ? "" : Number(form.intervalValue)}
                        onChange={(value) =>
                          setForm((v) => ({ ...v, intervalValue: String(value) }))
                        }
                      />
                      <Select
                        label="频率单位"
                        value={form.intervalUnit}
                        onChange={(value) =>
                          setForm((v) => {
                            const unit = (value as "hours" | "days") ?? "days";
                            const hours =
                              Number(v.intervalValue) * (v.intervalUnit === "days" ? 24 : 1);
                            return {
                              ...v,
                              intervalUnit: unit,
                              intervalValue: String(unit === "days" ? hours / 24 : hours),
                            };
                          })
                        }
                        data={[
                          { label: "天", value: "days" },
                          { label: "小时", value: "hours" },
                        ]}
                      />
                    </>
                  ) : (
                    <Box />
                  )}
                </SimpleGrid>
                <Group justify="flex-end">
                  <Button variant="default" onClick={() => setFormOpen(false)}>
                    取消
                  </Button>
                  <Button loading={saveMutation.isPending} onClick={saveTask}>
                    保存订阅
                  </Button>
                </Group>
              </Stack>
            </Paper>
          )}
          {tasksQuery.isError && (
            <Text c="red" size="sm">
              {(tasksQuery.error as Error).message}
            </Text>
          )}
          {tasksQuery.isLoading ? (
            <Text c="dimmed" ta="center" py="xl">
              加载订阅任务…
            </Text>
          ) : tasks.length === 0 ? (
            <Text c="dimmed" ta="center" py="xl">
              暂无欧美订阅任务，点击「添加订阅」创建第一个任务。
            </Text>
          ) : (
            <SimpleGrid cols={{ base: 1, md: 2 }} spacing="sm">
              {tasks.map((task) => (
                <TaskCard
                  key={task.id}
                  task={task}
                  toggle={() => toggleMutation.mutate({ id: task.id, enabled: !task.auto_enabled })}
                  run={() => runMutation.mutate(task.id)}
                  edit={() => editForm(task)}
                  remove={() => deleteTask(task)}
                />
              ))}
            </SimpleGrid>
          )}
        </Stack>
      </Modal>
    </Stack>
  );
}
