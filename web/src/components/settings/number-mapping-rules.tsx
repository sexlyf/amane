import {
  Button,
  Group,
  Modal,
  Pagination,
  Paper,
  Select,
  SimpleGrid,
  Stack,
  Text,
  TextInput,
  Title,
} from "@mantine/core";
import { IconEdit, IconPlus, IconTrash } from "@tabler/icons-react";
import { notifications } from "@mantine/notifications";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { HintedActionIcon } from "@/components/common/hinted-action-icon";

const PREFIX_RULE_MARKER = "@amane-prefix-v1:";
const PAGE_SIZE = 10;

interface PrefixRule {
  local_prefix: string;
  source_prefix: string;
  number_width: 2 | 3;
}

interface NumberMappingRulesProps {
  numberMappingRules: string[];
  uncollectedNumberMappingRules: string[];
  saving: boolean;
  onSave: (rules: string[]) => Promise<void>;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function parsePrefixRule(value: string): PrefixRule | null {
  if (!value.startsWith(PREFIX_RULE_MARKER)) return null;
  try {
    const parsed: unknown = JSON.parse(value.slice(PREFIX_RULE_MARKER.length));
    if (!isRecord(parsed)) return null;
    const localPrefix = parsed.local_prefix;
    const sourcePrefix = parsed.source_prefix;
    const numberWidth = parsed.number_width;
    if (
      typeof localPrefix !== "string" ||
      typeof sourcePrefix !== "string" ||
      (numberWidth !== 2 && numberWidth !== 3)
    ) {
      return null;
    }
    return {
      local_prefix: localPrefix.trim().toUpperCase(),
      source_prefix: sourcePrefix.trim().toUpperCase(),
      number_width: numberWidth,
    };
  } catch {
    return null;
  }
}

function serializePrefixRule(rule: PrefixRule): string {
  return PREFIX_RULE_MARKER + JSON.stringify(rule);
}

function mergeRules(normal: string[], reverse: string[]): string[] {
  return [...new Set([...normal, ...reverse])];
}

function sampleDigits(width: 2 | 3): string {
  return width === 2 ? "02" : "013";
}

function MappingRuleCard({
  value,
  index,
  onEdit,
  onDelete,
}: {
  value: string;
  index: number;
  onEdit: (index: number, rule: PrefixRule) => void;
  onDelete: (index: number) => void;
}) {
  const { t } = useTranslation("settings");
  const rule = parsePrefixRule(value);
  if (!rule) return null;

  const digits = sampleDigits(rule.number_width);
  return (
    <Paper withBorder radius="md" p="md">
      <Stack gap="xs">
        <Group justify="space-between" wrap="nowrap" gap="xs">
          <Text fw={600} size="sm" style={{ minWidth: 0, overflowWrap: "anywhere" }}>
            {rule.local_prefix} ↔ {rule.source_prefix}
          </Text>
          <Group gap={4} wrap="nowrap">
            <HintedActionIcon
              label={t("numberMappings.edit")}
              variant="subtle"
              onClick={() => onEdit(index, rule)}
            >
              <IconEdit size={16} />
            </HintedActionIcon>
            <HintedActionIcon
              label={t("numberMappings.delete")}
              variant="subtle"
              color="red"
              onClick={() => onDelete(index)}
            >
              <IconTrash size={16} />
            </HintedActionIcon>
          </Group>
        </Group>
        <Stack gap={2}>
          <Text size="xs" c="dimmed">
            {t("numberMappings.forwardLabel")}
          </Text>
          <Text size="sm" ff="monospace" style={{ overflowWrap: "anywhere" }}>
            {rule.local_prefix}
            {digits} → {rule.source_prefix}
            {digits}
          </Text>
          <Text size="xs" c="dimmed">
            {t("numberMappings.reverseLabel")}
          </Text>
          <Text size="sm" ff="monospace" style={{ overflowWrap: "anywhere" }}>
            {rule.source_prefix}
            {digits} → {rule.local_prefix}
            {digits}
          </Text>
        </Stack>
      </Stack>
    </Paper>
  );
}

export function NumberMappingRules({
  numberMappingRules,
  uncollectedNumberMappingRules,
  saving,
  onSave,
}: NumberMappingRulesProps) {
  const { t } = useTranslation("settings");
  const [rules, setRules] = useState(() =>
    mergeRules(numberMappingRules, uncollectedNumberMappingRules),
  );
  const [page, setPage] = useState(1);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingIndex, setEditingIndex] = useState<number | null>(null);
  const [draft, setDraft] = useState<PrefixRule>({
    local_prefix: "",
    source_prefix: "",
    number_width: 3,
  });

  useEffect(() => {
    setRules(mergeRules(numberMappingRules, uncollectedNumberMappingRules));
  }, [numberMappingRules, uncollectedNumberMappingRules]);

  const pageCount = Math.max(1, Math.ceil(rules.length / PAGE_SIZE));
  const currentPage = Math.min(page, pageCount);
  const start = (currentPage - 1) * PAGE_SIZE;
  const visible = rules.slice(start, start + PAGE_SIZE);

  function openCreate() {
    setEditingIndex(null);
    setDraft({ local_prefix: "", source_prefix: "", number_width: 3 });
    setModalOpen(true);
  }

  function openEdit(index: number, rule: PrefixRule) {
    setEditingIndex(index);
    setDraft(rule);
    setModalOpen(true);
  }

  async function deleteRule(index: number) {
    if (!window.confirm(t("numberMappings.deleteConfirm"))) return;
    const next = rules.filter((_, itemIndex) => itemIndex !== index);
    try {
      await onSave(next);
      setRules(next);
      setPage(Math.min(currentPage, Math.max(1, Math.ceil(next.length / PAGE_SIZE))));
    } catch {
      // The shared config mutation reports the failure.
    }
  }

  async function saveRule() {
    const rule: PrefixRule = {
      local_prefix: draft.local_prefix.trim().toUpperCase(),
      source_prefix: draft.source_prefix.trim().toUpperCase(),
      number_width: draft.number_width,
    };
    if (!rule.local_prefix || !rule.source_prefix) {
      notifications.show({ color: "red", message: t("numberMappings.prefixRequired") });
      return;
    }
    const duplicateLocal = rules.some(
      (value, index) =>
        index !== editingIndex && parsePrefixRule(value)?.local_prefix === rule.local_prefix,
    );
    if (duplicateLocal) {
      notifications.show({ color: "red", message: t("numberMappings.duplicateLocal") });
      return;
    }
    const duplicateSource = rules.some(
      (value, index) =>
        index !== editingIndex && parsePrefixRule(value)?.source_prefix === rule.source_prefix,
    );
    if (duplicateSource) {
      notifications.show({ color: "red", message: t("numberMappings.duplicateSource") });
      return;
    }

    const next = [...rules];
    const encoded = serializePrefixRule(rule);
    if (editingIndex === null) next.push(encoded);
    else next[editingIndex] = encoded;

    try {
      await onSave(next);
      setRules(next);
      setModalOpen(false);
      setEditingIndex(null);
    } catch {
      // The shared config mutation reports the failure.
    }
  }

  const hasPreview = Boolean(draft.local_prefix.trim() && draft.source_prefix.trim());
  const digits = sampleDigits(draft.number_width);
  const forwardPreview = hasPreview
    ? draft.local_prefix.trim().toUpperCase() +
      digits +
      " → " +
      draft.source_prefix.trim().toUpperCase() +
      digits
    : "—";
  const reversePreview = hasPreview
    ? draft.source_prefix.trim().toUpperCase() +
      digits +
      " → " +
      draft.local_prefix.trim().toUpperCase() +
      digits
    : "—";

  return (
    <Stack gap="md">
      <Group justify="space-between" align="center">
        <Title order={2}>{t("numberMappings.title")}</Title>
        <Button leftSection={<IconPlus size={16} />} onClick={openCreate}>
          {t("numberMappings.add")}
        </Button>
      </Group>

      {rules.length === 0 ? (
        <Text c="dimmed" size="sm" ta="center" py="md">
          {t("numberMappings.empty")}
        </Text>
      ) : (
        <>
          <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
            {visible.map((value, offset) => {
              const index = start + offset;
              if (!parsePrefixRule(value)) return null;
              return (
                <MappingRuleCard
                  key={index}
                  value={value}
                  index={index}
                  onEdit={openEdit}
                  onDelete={(itemIndex) => void deleteRule(itemIndex)}
                />
              );
            })}
          </SimpleGrid>
          {pageCount > 1 && (
            <Group justify="center">
              <Pagination value={currentPage} onChange={setPage} total={pageCount} />
            </Group>
          )}
        </>
      )}

      <Modal
        opened={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editingIndex === null ? t("numberMappings.add") : t("numberMappings.edit")}
        size="lg"
        centered
      >
        <Stack gap="md">
          <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="sm">
            <TextInput
              label={t("numberMappings.localPrefix")}
              value={draft.local_prefix}
              onChange={(event) => {
                const localPrefix = event.currentTarget.value.toUpperCase();
                setDraft((current) => ({
                  ...current,
                  local_prefix: localPrefix,
                }));
              }}
            />
            <TextInput
              label={t("numberMappings.sourcePrefix")}
              value={draft.source_prefix}
              onChange={(event) => {
                const sourcePrefix = event.currentTarget.value.toUpperCase();
                setDraft((current) => ({
                  ...current,
                  source_prefix: sourcePrefix,
                }));
              }}
            />
            <Select
              label={t("numberMappings.numberWidth")}
              value={String(draft.number_width)}
              onChange={(value) => {
                if (value === "2" || value === "3") {
                  setDraft((current) => ({
                    ...current,
                    number_width: value === "2" ? 2 : 3,
                  }));
                }
              }}
              data={[
                { value: "2", label: t("numberMappings.twoDigits") },
                { value: "3", label: t("numberMappings.threeDigits") },
              ]}
            />
          </SimpleGrid>
          <Stack gap="xs">
            <Text fw={600}>{t("numberMappings.autoResult")}</Text>
            <Text size="sm" c="dimmed">
              {t("numberMappings.forwardLabel")}
            </Text>
            <Text fw={700} ff="monospace" style={{ overflowWrap: "anywhere" }}>
              {forwardPreview}
            </Text>
            <Text size="sm" c="dimmed">
              {t("numberMappings.reverseLabel")}
            </Text>
            <Text fw={700} ff="monospace" style={{ overflowWrap: "anywhere" }}>
              {reversePreview}
            </Text>
            <Text size="sm" c="dimmed">
              {t("numberMappings.reverseGenerated")}
            </Text>
          </Stack>
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setModalOpen(false)}>
              {t("numberMappings.cancel")}
            </Button>
            <Button loading={saving} disabled={saving} onClick={() => void saveRule()}>
              {t("numberMappings.save")}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
