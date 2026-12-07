import { Paper, Stack, Tabs, Text, Title } from "@mantine/core";
import { createFileRoute } from "@tanstack/react-router";
import { DmmIdentityMappings } from "@/components/dmm-identity-mappings";

export const Route = createFileRoute("/uncensored-mappings")({
  component: UncensoredMappingsPage,
});

function UncensoredMappingsPage() {
  return (
    <Stack gap="md" pb={80}>
      <div>
        <Title order={2}>未收录映射管理</Title>
        <Text c="dimmed" size="sm">
          各未收录模式的映射独立保存；10musume、1pondo、Pacopacomama 共用演员与 TAG
          映射；Caribbeancom 与 HEYZO 的演员、TAG 映射分别独立保存。
        </Text>
      </div>
      <Tabs defaultValue="aventertainments-tags" keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="aventertainments-tags">AVEntertainments TAG映射</Tabs.Tab>
          <Tabs.Tab value="streaming-actors">10mu+1pon+paco 演员映射</Tabs.Tab>
          <Tabs.Tab value="streaming-tags">10mu+1pon+paco TAG映射</Tabs.Tab>
          <Tabs.Tab value="caribbeancom-actors">Caribbeancom演员映射</Tabs.Tab>
          <Tabs.Tab value="heyzo-actors">HEYZO演员映射</Tabs.Tab>
          <Tabs.Tab value="heyzo-tags">HEYZO TAG映射</Tabs.Tab>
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
            <DmmIdentityMappings
              kind="actors"
              apiBase="/api/uncollected-streaming/mapping-admin"
              titleOverride="10mu+1pon+paco 演员映射"
              excelImportEnabled={false}
            />
          </Paper>
        </Tabs.Panel>
        <Tabs.Panel value="streaming-tags" pt="md">
          <Paper p="md" withBorder>
            <DmmIdentityMappings
              kind="tags"
              apiBase="/api/uncollected-streaming/mapping-admin"
              titleOverride="10mu+1pon+paco TAG映射"
              excelImportEnabled={false}
            />
          </Paper>
        </Tabs.Panel>
        <Tabs.Panel value="caribbeancom-actors" pt="md">
          <Paper p="md" withBorder>
            <DmmIdentityMappings
              kind="actors"
              apiBase="/api/uncollected-streaming/caribbeancom-mapping-admin"
              titleOverride="Caribbeancom演员映射"
              excelImportEnabled={false}
            />
          </Paper>
        </Tabs.Panel>
        <Tabs.Panel value="heyzo-actors" pt="md">
          <Paper p="md" withBorder>
            <DmmIdentityMappings
              kind="actors"
              apiBase="/api/uncollected-streaming/heyzo-mapping-admin"
              titleOverride="HEYZO演员映射"
              excelImportEnabled={false}
            />
          </Paper>
        </Tabs.Panel>
        <Tabs.Panel value="heyzo-tags" pt="md">
          <Paper p="md" withBorder>
            <DmmIdentityMappings
              kind="tags"
              apiBase="/api/uncollected-streaming/heyzo-mapping-admin"
              titleOverride="HEYZO TAG映射"
              excelImportEnabled={false}
            />
          </Paper>
        </Tabs.Panel>
      </Tabs>
    </Stack>
  );
}
