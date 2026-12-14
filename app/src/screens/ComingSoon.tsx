import { Card, PageTitle } from "../components/ui";

export function ComingSoon({ title, children }: { title: string; children: string }) {
  return (
    <div>
      <PageTitle>{title}</PageTitle>
      <Card>
        <p className="text-lg font-medium">Coming soon</p>
        <p className="mt-1 text-muted">{children}</p>
      </Card>
    </div>
  );
}
