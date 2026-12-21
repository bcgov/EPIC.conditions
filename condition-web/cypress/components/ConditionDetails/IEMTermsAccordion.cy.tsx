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
import { theme } from "../../../src/styles/theme";
import IEMTermsAccordion from "../../../src/components/ConditionDetails/ConditionAttribute/IEMTerms/IEMTermsAccordion";
import { createDefaultCondition } from "../../../src/models/Condition";
import { mockAuth } from "../../utils/testUtils";

describe("IEMTermsAccordion", () => {
  const terms = {
    id: "12",
    name: "IEM Terms of Engagement 1",
    is_approved: false,
    attributes: [],
  };

  const mountAccordion = () => {
    const onDelete = cy.stub().as("onDelete");
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    // The accordion's hooks read route params, so it has to render inside a router.
    const rootRoute = createRootRoute({
      component: () => (
        <IEMTermsAccordion
          attributes={terms}
          title={terms.name}
          condition={{ ...createDefaultCondition(), condition_id: 999 }}
          setCondition={() => {}}
          onDelete={onDelete}
        />
      ),
    });
    const router = createRouter({
      routeTree: rootRoute,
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

  beforeEach(() => {
    cy.viewport(1280, 800);
    cy.intercept("GET", "**/attributekeys/condition/999*", { body: [] });
  });

  it("refers to IEM Terms of Engagement in the delete dialog", () => {
    mountAccordion();

    cy.get('button[aria-label="Delete IEM Terms of Engagement"]').click();

    cy.get(".MuiModal-root").within(() => {
      cy.contains("h6", "Delete IEM Terms of Engagement").should("be.visible");
      cy.contains("By deleting this IEM Terms of Engagement").should("be.visible");
      cy.contains("Management Plan").should("not.exist");
      cy.contains("button", "Confirm").click();
    });

    cy.get("@onDelete").should("have.been.calledOnceWith", "12");
  });
});
