import { Paper, Stack, Tabs, Text, Title } from "@mantine/core";
import { createFileRoute } from "@tanstack/react-router";
import { DmmIdentityMappings } from "@/components/dmm-identity-mappings";

export const Route = createFileRoute("/uncensored-mappings")({
  component: UncensoredMappingsPage,
});

const STREAMING_SOURCES = [
  { value: "10musume", label: "10musume" },
  { value: "1pondo", label: "1pondo" },
  { value: "pacopacomama", label: "Pacopacomama" },
];

function StreamingMappingTabs({ kind }: { kind: "actors" | "tags" }) {
  return (
    <Tabs defaultValue="10musume" keepMounted={false}>
      <Tabs.List>
        {STREAMING_SOURCES.map((source) => (
          <Tabs.Tab key={source.value} value={source.value}>
            {source.label}
          </Tabs.Tab>
        ))}
      </Tabs.List>
      {STREAMING_SOURCES.map((source) => (
        <Tabs.Panel key={source.value} value={source.value} pt="md">
          <DmmIdentityMappings
            kind={kind}
            apiBase={`/api/uncollected-streaming/mapping-admin/${source.value}`}
            titleOverride={`${source.label} ${kind === "actors" ? "演员映射" : "TAG映射"}`}
            excelImportEnabled={false}
          />
        </Tabs.Panel>
      ))}
    </Tabs>
  );
}

function UncensoredMappingsPage() {
  return (
    <Stack gap="md" pb={80}>
      <div>
        <Title order={2}>映射管理</Title>
        <Text c="dimmed" size="sm">
          各未收录模式的映射独立保存；流媒体三站分别维护 ID，不共用命名空间。
        </Text>
      </div>
      <Tabs defaultValue="aventertainments-tags" keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="aventertainments-tags">AVEntertainments TAG映射</Tabs.Tab>
          <Tabs.Tab value="streaming-actors">10mu+1pon+paco 演员映射</Tabs.Tab>
          <Tabs.Tab value="streaming-tags">10mu+1pon+paco TAG映射</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="aventertainments-tags" pt="md">
          <Paper p="md" withBorder>
            <DmmIdentityMappings
              kind="tags"
              apiBase="/api/uncollected-aventertainments/mapping-admin"
              titleOverride="AVEntertainments TAG映射"
            />
          </Paper>
        </Tabs.Panel>
        <Tabs.Panel value="streaming-actors" pt="md">
          <Paper p="md" withBorder>
            <StreamingMappingTabs kind="actors" />
          </Paper>
        </Tabs.Panel>
        <Tabs.Panel value="streaming-tags" pt="md">
          <Paper p="md" withBorder>
            <StreamingMappingTabs kind="tags" />
          </Paper>
        </Tabs.Panel>
      </Tabs>
    </Stack>
  );
}
