import { Stack, Tabs, Text, Title } from "@mantine/core";
import { createFileRoute } from "@tanstack/react-router";
import { DmmIdentityMappings } from "@/components/dmm-identity-mappings";
import { HarmonyMappingPanel } from "@/components/dmm-harmony-mapping";

export const Route = createFileRoute("/dmm-mappings")({ component: DmmMappingsPage });

function DmmMappingsPage() {
  return (
    <Stack gap="md" pb={80}>
      <div>
        <Title order={2}>DMM映射</Title>
        <Text c="dimmed" size="sm">
          集中管理 DMM 刮削及未收录作品检索使用的映射关系。
        </Text>
      </div>
      <Tabs defaultValue="harmony" keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="harmony">DMM和谐词映射</Tabs.Tab>
          <Tabs.Tab value="actors">DMM未收录作品演员映射</Tabs.Tab>
          <Tabs.Tab value="tags">DMM未收录作品标签映射</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="harmony" pt="md">
          <HarmonyMappingPanel />
        </Tabs.Panel>
        <Tabs.Panel value="actors" pt="md">
          <DmmIdentityMappings kind="actors" titleOverride="DMM未收录作品演员映射" />
        </Tabs.Panel>
        <Tabs.Panel value="tags" pt="md">
          <DmmIdentityMappings kind="tags" titleOverride="DMM未收录作品标签映射" />
        </Tabs.Panel>
      </Tabs>
    </Stack>
  );
}
