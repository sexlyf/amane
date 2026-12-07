import { Paper, Stack, Text, Title } from "@mantine/core";
import { createFileRoute } from "@tanstack/react-router";
import { DmmIdentityMappings } from "@/components/dmm-identity-mappings";

export const Route = createFileRoute("/uncensored-mappings")({
  component: UncensoredMappingsPage,
});

function UncensoredMappingsPage() {
  return (
    <Stack gap="md" pb={80}>
      <div>
        <Title order={2}>无码映射</Title>
        <Text c="dimmed" size="sm">
          管理无码来源各自独立的 TAG 与演员 ID 映射。
        </Text>
      </div>
      <Paper p="md" withBorder>
        <Title order={3} mb="sm">AVEntertainments TAG映射</Title>
        <DmmIdentityMappings
          kind="tags"
          apiBase="/api/uncollected-aventertainments/mapping-admin"
          titleOverride="AVEntertainments TAG映射"
        />
      </Paper>
      <Paper p="md" withBorder>
        <Title order={3}>10musume TAG映射</Title>
        <Text c="dimmed" size="sm">独立存储与管理接口正在接入；不会与 AVEntertainments 或 DMM 共用映射数据。</Text>
      </Paper>
      <Paper p="md" withBorder>
        <Title order={3}>10musume 演员映射</Title>
        <Text c="dimmed" size="sm">独立存储与自动累积链路正在接入；不会与其他来源共用演员 ID。</Text>
      </Paper>
    </Stack>
  );
}
