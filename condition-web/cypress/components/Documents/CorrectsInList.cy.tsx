import { mount } from "cypress/react18";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthContext } from "react-oidc-context";
import { createMemoryHistory, createRouter, RouterProvider } from "@tanstack/react-router";
import { ThemeProvider } from "@mui/material/styles";
import { theme } from "../../../src/styles/theme";
import { AppConfig } from "../../../src/utils/config";
import { routeTree } from "../../../src/routeTree.gen";
import { mockAuthentication, mockStaffUser } from "../../utils/mockConstants";
import { mockAuth, setupTokenStorage } from "../../utils/testUtils";

const PROJECT = "project-1";
const CERTIFICATES = 1;
const OTHER_ORDERS = 3;

const certificate = {
  document_id: "certificate-1",
  document_label: "Environmental Assessment Certificate",
  document_type_id: 1,
  year_issued: 2015,
  status: true,
};
const otherOrder = {
  document_id: "other-order-1",
  document_label: "Other Order 1",
  document_type_id: 4,
  year_issued: 2019,
  status: true,
};
const amendment = {
  document_id: "amendment-1",
  document_label: "Amendment 1 to Other Order 1",
  document_type_id: 3,
  parent_document_id: otherOrder.document_id,
  year_issued: 2021,
  status: true,
};
const correctionOrder = (number: number, corrects: object[]) => ({
  document_id: `correction-order-${number}`,
  document_label: `Correction Order ${number}`,
  document_type_id: 5,
  year_issued: 2026,
  status: null,
  corrects,
});
const link = ({ document_id, document_label }: typeof certificate) => ({ document_id, document_label });

const openCategory = (categoryId: number, category: string, documents: object[]) => {
  const api = AppConfig.apiUrl;
  cy.intercept("GET", `${api}/**`, { body: [] });
  cy.intercept("GET", `${api}/users/guid/*`, { body: mockStaffUser });
  cy.intercept("GET", `${api}/document-category/project/${PROJECT}/category/${categoryId}`, {
    body: { project_name: "Example Project", document_category: category, documents },
  });
  const router = createRouter({
    routeTree,
    context: { authentication: mockAuth },
    history: createMemoryHistory({
      initialEntries: [`/documents/project/${PROJECT}/document-category/${categoryId}`],
    }),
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
  return router;
};

const headers = () => cy.get("thead th").then((cells) => [...cells].map((cell) => cell.innerText.trim()));
const correctsCell = (label: string) => cy.contains("tr", label).find("td").eq(1);

describe("Corrects in the Other Orders list", () => {
  beforeEach(() => {
    cy.viewport(1280, 900);
    setupTokenStorage();
  });

  it("shows a Corrects column after the name, with -- where nothing is corrected", () => {
    openCategory(OTHER_ORDERS, "Other Orders", [otherOrder, amendment, correctionOrder(1, [])]);

    cy.contains("Correction Order 1");
    headers().should("deep.equal", ["Document Name", "Corrects", "Year Issued", "Status"]);
    correctsCell("Correction Order 1").should("have.text", "--");
    cy.get("tbody tr").should("have.length", 3).each((row) => {
      cy.wrap(row).find("td").eq(1).should("have.text", "--");
    });
  });

  it("lists a Correction Order that is the only document", () => {
    openCategory(OTHER_ORDERS, "Other Orders", [correctionOrder(1, [link(certificate)])]);

    cy.get("tbody tr").should("have.length", 1);
    correctsCell("Correction Order 1").should("have.text", "Environmental Assessment Certificate");
  });

  it("puts each corrected document on its own line and links to its page", () => {
    const router = openCategory(OTHER_ORDERS, "Other Orders", [
      otherOrder, amendment, correctionOrder(2, [link(certificate), link(amendment)]),
    ]);

    correctsCell("Correction Order 2").find("a").should("have.length", 2).then((links) => {
      expect(links[0].innerText).to.equal("Environmental Assessment Certificate");
      expect(links[1].innerText).to.equal("Amendment 1 to Other Order 1");
      expect(links[1].getBoundingClientRect().top).to.be.at.least(links[0].getBoundingClientRect().bottom - 1);
    });
    correctsCell("Correction Order 2").contains("a", "Amendment 1").click().then(() => {
      expect(router.state.location.pathname).to.equal(`/conditions/project/${PROJECT}/document/amendment-1`);
    });
  });

  it("leaves the other categories without the column", () => {
    openCategory(CERTIFICATES, "Certificate and Amendments", [certificate]);

    cy.contains("Environmental Assessment Certificate");
    headers().should("deep.equal", ["Document Name", "Year Issued", "Status"]);
    cy.get("tbody td").should("have.length", 3);
  });
});
