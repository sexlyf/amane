import { Paper, Stack, Tabs, Text, Title } from "@mantine/core";
import { createFileRoute } from "@tanstack/react-router";
import { DmmIdentityMappings } from "@/components/dmm-identity-mappings";
import { HarmonyMappingPanel } from "@/components/dmm-harmony-mapping";

export const Route = createFileRoute("/uncensored-mappings")({
  component: UncensoredMappingsPage,
});

function UncensoredMappingsPage() {
  return (
    <Stack gap="md" pb={80}>
      <div>
        <Title order={2}>未收录映射管理</Title>
        <Text c="dimmed" size="sm">
          各未收录模式的映射独立保存；10musume、1pondo、Pacopacomama 共用演员与 TAG 映射；HEYZO
          的演员、TAG 映射独立保存。
        </Text>
      </div>
      <Tabs defaultValue="dmm-harmony" keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="dmm-harmony">DMM和谐词</Tabs.Tab>
          <Tabs.Tab value="actors">演员</Tabs.Tab>
          <Tabs.Tab value="tags">TAG</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="dmm-harmony" pt="md">
          <HarmonyMappingPanel showTitle={false} />
        </Tabs.Panel>
        <Tabs.Panel value="actors" pt="md">
          <Tabs defaultValue="dmm" keepMounted={false}>
            <Tabs.List>
              <Tabs.Tab value="dmm">DMM</Tabs.Tab>
              <Tabs.Tab value="streaming">10mu+1pon+paco</Tabs.Tab>
              <Tabs.Tab value="heyzo">HEYZO</Tabs.Tab>
            </Tabs.List>
            <Tabs.Panel value="dmm" pt="md">
              <Paper p="md" withBorder>
                <DmmIdentityMappings kind="actors" showTitle={false} />
              </Paper>
            </Tabs.Panel>
            <Tabs.Panel value="streaming" pt="md">
              <Paper p="md" withBorder>
                <DmmIdentityMappings
                  kind="actors"
                  apiBase="/api/uncollected-streaming/mapping-admin"
                  excelImportEnabled={false}
                  showTitle={false}
                />
              </Paper>
            </Tabs.Panel>
            <Tabs.Panel value="heyzo" pt="md">
              <Paper p="md" withBorder>
                <DmmIdentityMappings
                  kind="actors"
                  apiBase="/api/uncollected-streaming/heyzo-mapping-admin"
                  excelImportEnabled={false}
                  showTitle={false}
                />
              </Paper>
            </Tabs.Panel>
          </Tabs>
        </Tabs.Panel>
        <Tabs.Panel value="tags" pt="md">
          <Tabs defaultValue="dmm" keepMounted={false}>
            <Tabs.List>
              <Tabs.Tab value="dmm">DMM</Tabs.Tab>
              <Tabs.Tab value="aventertainments">AVEntertainments</Tabs.Tab>
              <Tabs.Tab value="streaming">10mu+1pon+paco</Tabs.Tab>
              <Tabs.Tab value="heyzo">HEYZO</Tabs.Tab>
            </Tabs.List>
            <Tabs.Panel value="dmm" pt="md">
              <Paper p="md" withBorder>
                <DmmIdentityMappings kind="tags" showTitle={false} />
              </Paper>
            </Tabs.Panel>
            <Tabs.Panel value="aventertainments" pt="md">
              <Paper p="md" withBorder>
                <DmmIdentityMappings
                  kind="tags"
                  apiBase="/api/uncollected-aventertainments/mapping-admin"
                  showTitle={false}
                  showTagImportHint={false}
                />
              </Paper>
            </Tabs.Panel>
            <Tabs.Panel value="streaming" pt="md">
              <Paper p="md" withBorder>
                <DmmIdentityMappings
                  kind="tags"
                  apiBase="/api/uncollected-streaming/mapping-admin"
                  excelImportEnabled={false}
                  showTitle={false}
                  showTagImportHint={false}
                />
              </Paper>
            </Tabs.Panel>
            <Tabs.Panel value="heyzo" pt="md">
              <Paper p="md" withBorder>
                <DmmIdentityMappings
                  kind="tags"
                  apiBase="/api/uncollected-streaming/heyzo-mapping-admin"
                  excelImportEnabled={false}
                  showTitle={false}
                  showTagImportHint={false}
                />
              </Paper>
            </Tabs.Panel>
          </Tabs>
        </Tabs.Panel>
      </Tabs>
    </Stack>
  );
}
