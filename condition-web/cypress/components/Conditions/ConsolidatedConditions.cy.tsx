import { mount } from "cypress/react18";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthContext } from "react-oidc-context";
import { createMemoryHistory, createRouter, RouterProvider } from "@tanstack/react-router";
import { ThemeProvider } from "@mui/material/styles";
import { theme } from "../../../src/styles/theme";
import { AppConfig } from "../../../src/utils/config";
import { routeTree } from "../../../src/routeTree.gen";
import { useConditionFilters } from "../../../src/components/Filters/conditionFilterStore";
import { mockAuthentication, mockStaffUser } from "../../utils/mockConstants";
import { mockAuth, setupTokenStorage } from "../../utils/testUtils";

const PROJECT = "project-1";

const condition = (number: string, name: string, source: string, changedBy: string | null) => ({
  condition_id: Number(number),
  condition_number: number,
  condition_name: name,
  is_approved: true,
  year_issued: 2026,
  topic_tags: ["Example tag"],
  source_document: source,
  amendment_names: changedBy,
  effective_document_id: "document-1",
  subconditions: [],
});

const conditions = [
  condition("1", "Unchanged", "Certificate", null),
  condition("2", "Corrected", "Certificate", "Correction Order 1"),
  condition("3", "Amended", "Certificate", "Amendment 1"),
  condition("4", "Added by order", "Correction Order 1", null),
];

const openPage = () => {
  const api = AppConfig.apiUrl;
  cy.intercept("GET", `${api}/**`, { body: [] });
  cy.intercept("GET", `${api}/users/guid/*`, { body: mockStaffUser });
  cy.intercept("GET", `${api}/conditions/project/${PROJECT}?*`, {
    body: { project_name: "Example Project", document_category: "Certificate and Amendments", conditions },
  });
  const router = createRouter({
    routeTree,
    context: { authentication: mockAuth },
    history: createMemoryHistory({ initialEntries: [`/projects/${PROJECT}/consolidated-conditions`] }),
  });
  mount(
    <ThemeProvider theme={theme}>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <AuthContext.Provider value={mockAuth}>
          <RouterProvider router={router} context={{ authentication: mockAuthentication }} />
        </AuthContext.Provider>
      </QueryClientProvider>
    </ThemeProvider>
  );
  cy.get("table tbody tr").should("have.length", conditions.length);
};

const expectNames = (names: string[]) =>
  cy.get("table tbody tr").should(($rows) => {
    // Cells: Amended/Corrected In, number, name, tags, year, Source Document, ...
    expect([...$rows].map((row) => row.cells[2].textContent)).to.deep.equal(names);
  });

const row = (name: string) => cy.contains("table tbody tr", name);
const filter = (label: string) => cy.contains('[role="combobox"]', label);
const sortBy = (label: string) => cy.contains("table thead span", label).click();

describe("Consolidated conditions with Correction Orders", () => {
  beforeEach(() => {
    cy.viewport(1400, 900);
    setupTokenStorage();
    useConditionFilters.getState().resetFilters();
    openPage();
  });

  it("labels the column and filter Amended/Corrected In", () => {
    cy.get("table thead th").first().should("have.text", "Amended/Corrected In");
    filter("Amended/Corrected In").should("be.visible");
  });

  it("names the order on a corrected condition and as the source of a new one", () => {
    row("Corrected").find("td").first().should("have.text", "Correction Order 1");
    row("Corrected").find("td").eq(5).should("have.text", "Certificate");
    row("Added by order").find("td").first().should("have.text", "--");
    row("Added by order").find("td").eq(5).should("have.text", "Correction Order 1");
  });

  it("filters by the order that corrected a condition", () => {
    filter("Amended/Corrected In").click();
    cy.contains('[role="option"]', "Correction Order 1").click();
    expectNames(["Corrected"]);
  });

  it("filters by the order that added a condition", () => {
    filter("Source Document").click();
    cy.contains('[role="option"]', "Correction Order 1").click();
    expectNames(["Added by order"]);
  });

  it("sorts orders with the other documents in both columns", () => {
    sortBy("Amended/Corrected In");
    expectNames(["Unchanged", "Added by order", "Amended", "Corrected"]);
    sortBy("Source Document");
    expectNames(["Unchanged", "Corrected", "Amended", "Added by order"]);
    sortBy("Source Document");
    expectNames(["Added by order", "Unchanged", "Corrected", "Amended"]);
  });
});
