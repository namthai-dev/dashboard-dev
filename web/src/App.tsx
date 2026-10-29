import { BrowserRouter, Route, Routes } from "react-router-dom";

import { AppShell } from "./components/AppShell";
import { GuestOnly } from "./components/GuestOnly";
import { RequireAuth } from "./components/RequireAuth";
import { AuthPage } from "./pages/AuthPage";
import { DftRunPage } from "./pages/DftRunPage";
import { DvRunPage } from "./pages/DvRunPage";
import { HandoffDetailPage } from "./pages/HandoffDetailPage";
import { HandoffsPage } from "./pages/HandoffsPage";
import { HomePage } from "./pages/HomePage";
import { JobPage } from "./pages/JobPage";
import { ModuleDetailPage } from "./pages/ModuleDetailPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { ProjectDetailPage } from "./pages/ProjectDetailPage";
import { ProjectsPage } from "./pages/ProjectsPage";
import { RevisionDetailPage } from "./pages/RevisionDetailPage";
import { RevisionPage } from "./pages/RevisionPage";
import { PnrRunPage } from "./pages/PnrRunPage";
import { SignoffPage } from "./pages/SignoffPage";
import { StaRunPage } from "./pages/StaRunPage";
import { SynthesisRunPage } from "./pages/SynthesisRunPage";
import { WorkspacePage } from "./pages/WorkspacePage";
import { AuthProvider } from "./stores/auth";
import { BreadcrumbProvider } from "./stores/breadcrumbs";
import { ThemeProvider } from "./stores/theme";

export function App() {
  return (
    <ThemeProvider>
      <BrowserRouter>
        <AuthProvider>
          <BreadcrumbProvider>
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route element={<GuestOnly />}>
            <Route path="/signin" element={<AuthPage mode="signin" />} />
            <Route path="/signup" element={<AuthPage mode="signup" />} />
          </Route>
          <Route element={<RequireAuth />}>
            <Route element={<AppShell />}>
              <Route path="/projects" element={<ProjectsPage />} />
              <Route path="/projects/:projectId" element={<ProjectDetailPage />} />
              <Route
                path="/projects/:projectId/signoff"
                element={<SignoffPage />}
              />
              <Route path="/workspaces/:workspaceId" element={<WorkspacePage />} />
              <Route
                path="/workspaces/:workspaceId/revisions/:revisionId"
                element={<RevisionPage />}
              />
              <Route path="/modules/:moduleId" element={<ModuleDetailPage />} />
              <Route path="/jobs/:jobId" element={<JobPage />} />
              <Route path="/dv/runs/:runId" element={<DvRunPage />} />
              <Route
                path="/synthesis/runs/:runId"
                element={<SynthesisRunPage />}
              />
              <Route path="/dft/runs/:runId" element={<DftRunPage />} />
              <Route path="/sta/runs/:runId" element={<StaRunPage />} />
              <Route path="/pnr/runs/:runId" element={<PnrRunPage />} />
              <Route
                path="/revisions/:revisionId"
                element={<RevisionDetailPage />}
              />
              <Route path="/handoffs" element={<HandoffsPage />} />
              <Route
                path="/handoffs/:handoffId"
                element={<HandoffDetailPage />}
              />
            </Route>
          </Route>
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
          </BreadcrumbProvider>
        </AuthProvider>
      </BrowserRouter>
    </ThemeProvider>
  );
}
