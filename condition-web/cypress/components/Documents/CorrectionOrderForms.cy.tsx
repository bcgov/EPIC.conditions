import { mount } from "cypress/react18";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthContext } from "react-oidc-context";
import {
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
  RouterProvider,
} from "@tanstack/react-router";
import { ThemeProvider } from "@mui/material/styles";
import { theme } from "../../../src/styles/theme";
import { AppConfig } from "../../../src/utils/config";
import { DocumentEntryForm } from "../../../src/components/Documents/DocumentEntryForm";
import { DocumentExtractionForm } from "../../../src/components/Documents/DocumentExtractionForm";
import { useState } from "react";
import { useGetDocumentsByProject } from "../../../src/hooks/api/useDocuments";
import { DocumentTypeModel } from "../../../src/models/Document";
import { mockDocumentTypesWithCorrectionOrder, mockProjects } from "../../utils/mockConstants";
import { mockAuth, setupTokenStorage } from "../../utils/testUtils";

const OTHER_ORDERS = 3;
const project = mockProjects[0];
const documentTypes = mockDocumentTypesWithCorrectionOrder as DocumentTypeModel[];

// Mounts a form in a router; the document page is a stub that shows its URL.
let queryClient: QueryClient;

const mountInRouter = (form: JSX.Element) => {
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const rootRoute = createRootRoute();
  const indexRoute = createRoute({ getParentRoute: () => rootRoute, path: "/", component: () => form });
  const documentRoute = createRoute({
    getParentRoute: () => rootRoute,
    path: "/conditions/project/$projectId/document/$documentId",
    component: () => <div data-testid="document-page">Document page</div>,
  });
  const router = createRouter({
    routeTree: rootRoute.addChildren([indexRoute, documentRoute]),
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
  return router;
};

// The MUI date picker input has no placeholder or label to target.
const dateInput = 'input[type="tel"]';
const openType = () => cy.get("#document-type-selector").click();
const typeOptions = () => cy.get('li[role="option"]');

describe("Correction Order forms", () => {
  beforeEach(() => {
    cy.viewport(1280, 900);
    setupTokenStorage();
  });

  describe("Add Document form", () => {
    const mountEntry = (restrictToCategoryId: number) =>
      mountInRouter(
        <DocumentEntryForm
          documentType={documentTypes}
          projectArray={[project] as never}
          preselectedProject={project as never}
          restrictToCategoryId={restrictToCategoryId}
        />
      );

    it("offers Correction Order in Other Orders, after Amendment and Other Order", () => {
      mountEntry(OTHER_ORDERS);
      openType();
      typeOptions().should("have.length", 3);
      typeOptions().eq(0).should("have.text", "Amendment");
      typeOptions().eq(1).should("have.text", "Other Order");
      typeOptions().eq(2).should("have.text", "Correction Order");
    });

    it("does not offer Correction Order in Certificate and Amendments", () => {
      mountEntry(1);
      openType();
      typeOptions().should("not.contain.text", "Correction Order");
    });

    it("shows only label, date and link for a Correction Order", () => {
      mountEntry(OTHER_ORDERS);
      openType();
      typeOptions().contains("Correction Order").click();

      cy.contains("Document being amended").should("not.exist");
      cy.contains("Is this the most recent Amendment").should("not.exist");
      cy.contains("contain amendment(s)").should("not.exist");
      cy.get('input[placeholder="Document label"]').should("be.enabled");
      cy.get(dateInput).should("be.enabled");
      cy.get('input[placeholder="Link to document"]').should("be.enabled");
    });

    it("creates a Correction Order as a plain document and opens its page", () => {
      cy.intercept("POST", `${AppConfig.apiUrl}/documents/project/${project.project_id}`, {
        statusCode: 201,
        body: { document_id: "new-doc-id", project_id: project.project_id },
      }).as("createDocument");
      const router = mountEntry(OTHER_ORDERS);

      openType();
      typeOptions().contains("Correction Order").click();
      cy.get('input[placeholder="Document label"]').type("Correction Order 2");
      cy.get(dateInput).type("12/15/2026");
      cy.get('input[placeholder="Link to document"]').type("https://epic.example/co2");
      cy.contains("button", "Add").click();

      cy.wait("@createDocument").then(({ request }) => {
        expect(request.body).to.deep.include({
          document_label: "Correction Order 2",
          document_link: "https://epic.example/co2",
          document_type_id: 5,
          document_category_id: 3,
          date_issued: "2026-12-15",
        });
        expect(request.body).to.not.have.property("is_latest_amendment_added");
      });
      cy.get('[data-testid="document-page"]').should("exist");
      cy.then(() => {
        expect(router.state.location.pathname).to.equal(
          `/conditions/project/${project.project_id}/document/new-doc-id`
        );
      });
    });

    it("shows the new list when the picker is opened again after adding a document", () => {
      const listing = (labels: string[]) =>
        labels.map((document_label, i) => ({
          document_record_id: `rec-${i}`,
          document_id: `doc-${i}`,
          document_label,
          document_type_id: 4,
          document_category_id: 3,
        }));
      let documents = listing(["Order A", "Order B"]);
      cy.intercept({ method: "GET", pathname: `**/documents/project/${project.project_id}` }, (req) =>
        req.reply({ body: documents })
      ).as("getProjectDocuments");
      cy.intercept("POST", `${AppConfig.apiUrl}/documents/project/${project.project_id}`, {
        statusCode: 201,
        body: { document_id: "new-doc-id", project_id: project.project_id },
      }).as("createDocument");
      const router = mountEntry(OTHER_ORDERS);

      // Load the picker's list once.
      openType();
      typeOptions().contains("Amendment").click();
      cy.wait("@getProjectDocuments");
      cy.get("#document-selector").click();
      typeOptions().should("have.length", 2);
      cy.get("#document-selector").type("{esc}");

      // Create a Correction Order; the form closes on the new document's page.
      cy.get("#document-type-selector").clear().type("Correction");
      typeOptions().contains("Correction Order").click();
      cy.get('input[placeholder="Document label"]').type("Correction Order 2");
      cy.get(dateInput).type("12/15/2026");
      cy.contains("button", "Add").click();
      cy.wait("@createDocument");
      cy.get('[data-testid="document-page"]').should("exist");

      // The project now has another order; bring the picker back.
      cy.then(() => {
        documents = listing(["Order A", "Order B", "Order C"]);
        return router.navigate({ to: "/" });
      });
      openType();
      typeOptions().contains("Amendment").click();
      cy.wait("@getProjectDocuments");
      cy.get("#document-selector").click();
      typeOptions().should("have.length", 3);
      typeOptions().should("contain.text", "Order C");
    });

    describe("Document being amended", () => {
      const interceptProjectDocuments = (labels: [string, number][]) =>
        cy.intercept({ method: "GET", pathname: `**/documents/project/${project.project_id}` }, {
          body: labels.map(([document_label, document_type_id], i) => ({
            document_record_id: `rec-${i}`,
            document_id: `doc-${i}`,
            document_label,
            document_type_id,
            document_category_id: 3,
          })),
        }).as("getProjectDocuments");

      it("does not list Correction Orders", () => {
        interceptProjectDocuments([["Order A", 4], ["Order B", 4], ["Correction X", 5]]);
        mountEntry(OTHER_ORDERS);
        openType();
        typeOptions().contains("Amendment").click();
        cy.wait("@getProjectDocuments");

        cy.contains("Document being amended").should("exist");
        cy.get("#document-selector").click();
        typeOptions().should("have.length", 2);
        typeOptions().should("not.contain.text", "Correction X");
      });

      it("still renders when the project has no documents and the API answers {}", () => {
        // GET /documents/project/{id} answers {} rather than [] when nothing matches.
        cy.intercept({ method: "GET", pathname: `**/documents/project/${project.project_id}` }, { body: {} }).as(
          "getProjectDocuments"
        );
        mountEntry(OTHER_ORDERS);
        openType();
        typeOptions().contains("Amendment").click();
        cy.wait("@getProjectDocuments");

        cy.contains("Manual Document Entry").should("exist");
        cy.contains("Document being amended").should("not.exist");
      });

      it("can't be added while there is no document to amend", () => {
        interceptProjectDocuments([["Correction X", 5]]);
        mountEntry(OTHER_ORDERS);
        // Values typed under another type stay in the form, so only the button stops the save.
        openType();
        typeOptions().contains("Correction Order").click();
        cy.get('input[placeholder="Document label"]').type("Amendment 1");
        cy.get(dateInput).type("12/15/2026");
        cy.contains("button", "Add").should("be.enabled");
        cy.get("#document-type-selector").clear().type("Amend");
        typeOptions().contains("Amendment").click();
        cy.wait("@getProjectDocuments");

        cy.contains("button", "Add").should("be.disabled");
      });

      it("can be added once a document to amend is chosen", () => {
        interceptProjectDocuments([["Order A", 4], ["Order B", 4]]);
        mountEntry(OTHER_ORDERS);
        openType();
        typeOptions().contains("Amendment").click();
        cy.wait("@getProjectDocuments");
        cy.contains("button", "Add").should("be.disabled");

        cy.get("#document-selector").click();
        typeOptions().contains("Order B").click();
        cy.contains("button", "Add").should("be.enabled");
      });

      it("auto-selects the only Other Order when a Correction Order sits beside it", () => {
        interceptProjectDocuments([["Order A", 4], ["Correction X", 5]]);
        mountEntry(OTHER_ORDERS);
        openType();
        typeOptions().contains("Amendment").click();
        cy.wait("@getProjectDocuments");

        cy.contains("Is this the most recent Amendment to Order A?").should("exist");
        cy.contains("Document being amended").should("not.exist");
      });
    });
  });

  describe("project document list", () => {
    // A picker that loads on mount; the button hides and shows it.
    const Picker = () => {
      const { data } = useGetDocumentsByProject(true, project.project_id);
      return (
        <ul data-testid="picker">
          {((data || []) as { document_label: string }[]).map((d) => (
            <li key={d.document_label}>{d.document_label}</li>
          ))}
        </ul>
      );
    };
    const Harness = () => {
      const [shown, setShown] = useState(true);
      return (
        <>
          <button onClick={() => setShown((v) => !v)}>toggle</button>
          {shown && <Picker />}
        </>
      );
    };

    it("is requested again when a picker mounts after the list was invalidated", () => {
      let labels = [{ document_label: "Order A" }];
      cy.intercept({ method: "GET", pathname: `**/documents/project/${project.project_id}` }, (req) =>
        req.reply({ body: labels })
      ).as("getProjectDocuments");
      const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      mount(
        <QueryClientProvider client={client}>
          <AuthContext.Provider value={mockAuth}>
            <Harness />
          </AuthContext.Provider>
        </QueryClientProvider>
      );
      cy.wait("@getProjectDocuments");
      cy.get('[data-testid="picker"]').should("contain.text", "Order A");

      // Hide the picker, then invalidate while nothing is mounted, as creating a document does.
      cy.contains("button", "toggle").click();
      cy.then(() => {
        labels = [{ document_label: "Order A" }, { document_label: "Order B" }];
        return client.invalidateQueries({ queryKey: ["project-documents", project.project_id] });
      });
      cy.contains("button", "toggle").click();

      cy.wait("@getProjectDocuments");
      cy.get('[data-testid="picker"]').should("contain.text", "Order B");
    });
  });

  describe("Extraction form", () => {
    it("excludes Correction Order and says it must be added manually", () => {
      cy.intercept("GET", `${AppConfig.apiUrl}/projects/all`, {
        body: [{ project_id: project.project_id, project_name: project.project_name }],
      });
      cy.intercept("GET", `${AppConfig.apiUrl}/projects`, { body: mockProjects });
      cy.intercept({ method: "GET", pathname: "**/documents/project/*" }, { body: [] });
      mountInRouter(<DocumentExtractionForm documentType={documentTypes} />);

      cy.contains("Amendments and Correction Orders must be added manually.").should("exist");

      cy.get('input[role="combobox"]').first().click();
      cy.get('li[role="option"]').contains(project.project_name).click();
      cy.get('input[role="combobox"]').eq(1).click();
      typeOptions().should("contain.text", "Other Order");
      typeOptions().should("not.contain.text", "Correction Order");
    });
  });
});
