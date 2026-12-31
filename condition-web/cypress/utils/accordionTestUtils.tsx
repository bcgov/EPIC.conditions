import { ReactElement } from "react";
import { mount } from "cypress/react18";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthContext } from "react-oidc-context";
import {
  createMemoryHistory,
  createRootRoute,
  createRouter,
  RouterProvider,
} from "@tanstack/react-router";
import { ThemeProvider } from "@mui/material/styles";
import { theme } from "../../src/styles/theme";
import { useSnackbar } from "../../src/components/Shared/Snackbar/snackbarStore";
import { mockAuth } from "./testUtils";

// Every attribute a management plan or IEM terms package needs before it can be confirmed.
export const completeAttributes = [
  { id: "1", key: "Requires consultation", value: "false" },
  { id: "2", key: "Submitted to EAO for", value: "Review" },
  { id: "3", key: "Milestone(s) related to plan submission", value: "Pre-Construction" },
  { id: "4", key: "Project phases(s) related to plan implementation", value: "Construction" },
  { id: "5", key: "Time associated with submission milestone", value: "60 Days Before" },
];

// The accordions' hooks read route params, so they have to render inside a router.
export const mountAccordionInRouter = (Accordion: () => ReactElement) => {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const router = createRouter({
    routeTree: createRootRoute({ component: Accordion }),
    history: createMemoryHistory({ initialEntries: ["/"] }),
  });

  mount(
    <ThemeProvider theme={theme}>
      <QueryClientProvider client={queryClient}>
        <AuthContext.Provider value={mockAuth}>
          {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
          <RouterProvider router={router as any} />
        </AuthContext.Provider>
      </QueryClientProvider>
    </ThemeProvider>
  );
};

// Records every message sent to the snackbar. The snackbar only ever shows the
// latest one, so checking the page would miss a message that was replaced.
export const recordMessages = () => {
  const messages: string[] = [];
  const stop = useSnackbar.subscribe(({ isOpen, severity, message }) => {
    if (isOpen) messages.push(`${severity}: ${message}`);
  });
  return { messages, stop };
};
