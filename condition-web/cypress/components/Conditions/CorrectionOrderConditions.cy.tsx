import { mount } from "cypress/react18";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthContext } from "react-oidc-context";
import { createMemoryHistory, createRouter, RouterProvider } from "@tanstack/react-router";
import { ThemeProvider } from "@mui/material/styles";
import { theme } from "../../../src/styles/theme";
import { AppConfig } from "../../../src/utils/config";
import { routeTree } from "../../../src/routeTree.gen";
import SnackBarProvider from "../../../src/components/Shared/Snackbar/SnackBarProvider";
import { mockAuthentication, mockStaffUser } from "../../utils/mockConstants";
import { mockAuth, setupTokenStorage } from "../../utils/testUtils";

const PROJECT = "project-1";
const CERTIFICATE = "certificate-1";
const AMENDMENT = "amendment-1";
const OTHER_ORDER = "other-order-1";
const ORDER = "correction-order-2";
const EARLIER_ORDER = "correction-order-1";

const CERTIFICATES = "Certificate and Amendments";
const OTHER_ORDERS = "Other Orders";

const documentPath = (documentId: string) => `/conditions/project/${PROJECT}/document/${documentId}`;

const details = (documentId: string, label: string, typeId: number, category: string, corrects?: object[]) => ({
  project_name: "Example Project",
  document_id: documentId,
  document_label: label,
  document_type_id: typeId,
  document_category_id: category === CERTIFICATES ? 1 : 3,
  document_category: category,
  year_issued: 2026,
  ...(corrects ? { corrects } : {}),
});

const correctsCertificate = { document_id: CERTIFICATE, document_label: "Environmental Assessment Certificate" };
const correctsOtherOrder = { document_id: OTHER_ORDER, document_label: "Other Order 1" };

const condition = (id: number, number: string, name: string, type = "ADD") => ({
  condition_id: id,
  condition_number: number,
  condition_name: name,
  condition_type: type,
  is_approved: false,
  year_issued: 2026,
  topic_tags: ["Example tag"],
  subconditions: [{ subcondition_text: `${name} text`, subconditions: [] }],
});

// The API's answers, changed by a test when the server's data changes.
let documents: Record<string, ReturnType<typeof details>>;
let conditions: Record<string, ReturnType<typeof condition>[]>;

const lastSegment = (url: string) => new URL(url).pathname.split("/").pop() as string;

const interceptApi = () => {
  const api = AppConfig.apiUrl;
  cy.intercept("GET", `${api}/**`, { body: [] });
  cy.intercept("GET", `${api}/users/guid/*`, { body: mockStaffUser });
  cy.intercept({ method: "GET", url: `${api}/documents/*` }, (req) =>
    req.reply({ body: documents[lastSegment(req.url)] })
  ).as("getDocument");
  cy.intercept({ method: "GET", url: `${api}/documents/project/${PROJECT}?*` }, (req) => {
    const current = req.query.documentId;
    req.reply({
      body: Object.values(documents).filter(({ document_id }) => document_id !== current),
    });
  }).as("getProjectDocuments");
  cy.intercept({ method: "GET", url: `${api}/conditions/project/${PROJECT}/document/*?*` }, (req) =>
    req.reply({ body: { conditions: conditions[lastSegment(req.url)] ?? [] } })
  ).as("getConditions");
  cy.intercept({ method: "GET", url: `${api}/conditions/project/${PROJECT}/document/*/condition/*` }, (req) => {
    const documentId = new URL(req.url).pathname.split("/").slice(-3)[0];
    const id = Number(lastSegment(req.url));
    req.reply({
      body: {
        ...documents[documentId],
        condition: conditions[documentId].find((c) => c.condition_id === id),
      },
    });
  }).as("getCondition");
};

let queryClient: QueryClient;

const openPage = (path: string) => {
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createRouter({
    routeTree,
    context: { authentication: mockAuth },
    history: createMemoryHistory({ initialEntries: [path] }),
  });
  mount(
    <ThemeProvider theme={theme}>
      <QueryClientProvider client={queryClient}>
        <AuthContext.Provider value={mockAuth}>
          <SnackBarProvider />
          <RouterProvider router={router} context={{ authentication: mockAuthentication }} />
        </AuthContext.Provider>
      </QueryClientProvider>
    </ThemeProvider>
  );
  return router;
};

const addCondition = () => cy.contains("button", "Add Condition").click();
const picker = (index: number) => cy.get('.MuiModal-root input[role="combobox"]').eq(index);
const options = () => cy.get('li[role="option"]');
const next = () => cy.contains("button", "Next").click();
const chooseCertificateCondition = () => {
  picker(0).click();
  options().contains("Environmental Assessment Certificate").click();
  picker(1).click();
  options().contains("5 - Example condition name").click();
};

describe("Correction Order conditions", () => {
  beforeEach(() => {
    cy.viewport(1280, 900);
    setupTokenStorage();
    documents = {
      [CERTIFICATE]: details(CERTIFICATE, "Environmental Assessment Certificate", 1, CERTIFICATES),
      [AMENDMENT]: details(AMENDMENT, "Amendment 1 to Certificate", 3, CERTIFICATES),
      [OTHER_ORDER]: details(OTHER_ORDER, "Other Order 1", 4, OTHER_ORDERS),
      [EARLIER_ORDER]: details(EARLIER_ORDER, "Correction Order 1", 5, OTHER_ORDERS, []),
      [ORDER]: details(ORDER, "Correction Order 2", 5, OTHER_ORDERS, []),
    };
    conditions = {
      [CERTIFICATE]: [condition(101, "5", "Example condition name"), condition(102, "6", "Second condition")],
      [AMENDMENT]: [condition(201, "7", "Amended condition", "AMEND")],
      [OTHER_ORDER]: [condition(301, "8", "Order condition")],
      [ORDER]: [],
    };
    interceptApi();
  });

  describe("adding a condition to an order", () => {
    it("opens the modal with the correction wording", () => {
      const router = openPage(documentPath(ORDER));
      addCondition();

      cy.contains("Manual Condition Entry").should("be.visible");
      cy.contains("Correct Existing Condition").should("be.visible");
      cy.contains("Add New Condition").should("be.visible");
      cy.contains("Which document is this correcting?").should("be.visible");
      cy.contains("Amend Existing Condition").should("not.exist");
      cy.contains("Select from Existing Document").should("not.exist");
      cy.then(() => expect(router.state.location.pathname).to.equal(documentPath(ORDER)));
    });

    it("lists the project's other documents under their category", () => {
      openPage(documentPath(ORDER));
      cy.wait("@getProjectDocuments").its("request.query").should("deep.include", {
        documentId: ORDER,
        documentType: "5",
      });
      addCondition();
      picker(0).click();

      cy.get('[role="listbox"] > li').should(($groups) => {
        const groups = [...$groups].map((group) => ({
          heading: group.querySelector(".MuiAutocomplete-groupLabel")?.textContent,
          labels: [...group.querySelectorAll('[role="option"]')].map((option) => option.textContent),
        }));
        expect(groups).to.deep.equal([
          {
            heading: CERTIFICATES,
            labels: ["Environmental Assessment Certificate", "Amendment 1 to Certificate"],
          },
          { heading: OTHER_ORDERS, labels: ["Other Order 1", "Correction Order 1"] },
        ]);
      });
    });

    it("tells apart two documents with the same label", () => {
      cy.spy(window.console, "error").as("consoleError");
      documents[EARLIER_ORDER].document_label = "Other Order 1";
      conditions[EARLIER_ORDER] = [condition(401, "9", "Earlier order condition")];
      openPage(documentPath(ORDER));
      addCondition();
      picker(0).click();
      options().filter(':contains("Other Order 1")').should("have.length", 2).last().click();
      picker(1).click();
      options().should("have.length", 1).and("have.text", "9 - Earlier order condition");
      // Options keyed by label would collide.
      cy.get("@consoleError").should("not.have.been.calledWithMatch", /two children with the same key/);
    });

    it("corrects the chosen condition of the chosen document", () => {
      cy.intercept("POST", `${AppConfig.apiUrl}${documentPath(ORDER)}?*`, (req) => {
        conditions[ORDER] = [condition(501, "5", "Example condition name", "AMEND")];
        req.reply({ body: { condition_id: 501 } });
      }).as("createCondition");
      const router = openPage(documentPath(ORDER));
      addCondition();
      picker(0).click();
      options().contains("Environmental Assessment Certificate").click();
      picker(1).click();
      options().should("have.length", 2);
      options().eq(0).should("have.text", "5 - Example condition name");
      options().eq(1).should("have.text", "6 - Second condition");
      options().eq(1).click();
      cy.get(".MuiModal-root textarea").first().should("contain.value", "Second condition text");
      next();

      cy.wait("@createCondition").its("request.body").should("deep.include", {
        condition_id: 102,
        condition_type: "AMEND",
      });
      cy.wait("@getCondition");
      cy.then(() => expect(router.state.location.pathname).to.equal(`${documentPath(ORDER)}/condition/501`));
    });

    it("adds a new condition", () => {
      cy.intercept("POST", `${AppConfig.apiUrl}${documentPath(ORDER)}?*`, (req) => {
        conditions[ORDER] = [condition(502, "12", "Brand new")];
        req.reply({ body: { condition_id: 502 } });
      }).as("createCondition");
      openPage(documentPath(ORDER));
      addCondition();
      cy.contains("Add New Condition").click();
      cy.get('.MuiModal-root input[type="text"]').eq(0).type("12");
      cy.get('.MuiModal-root input[type="text"]').eq(1).type("Brand new");
      next();
      cy.wait("@createCondition").its("request.body").should("deep.equal", {
        condition_number: "12",
        condition_name: "Brand new",
        condition_type: "ADD",
      });
    });

    [
      {
        statusCode: 400,
        message: "This condition has already been replaced. Refresh the page and choose the current version.",
      },
      { statusCode: 409, message: "This condition has already been corrected in this Correction Order." },
    ].forEach(({ statusCode, message }) => {
      it(`shows the API's message on a ${statusCode}`, () => {
        cy.intercept("POST", `${AppConfig.apiUrl}${documentPath(ORDER)}?*`, { statusCode, body: { message } }).as(
          "createCondition"
        );
        openPage(documentPath(ORDER));
        addCondition();
        chooseCertificateCondition();
        next();
        cy.wait("@createCondition");
        cy.get(".MuiAlert-message").should("have.text", message);
        cy.contains("Manual Condition Entry").should("be.visible");
      });
    });
  });

  [
    { mode: "correcting", fill: chooseCertificateCondition },
    { mode: "adding", fill: () => cy.contains("Add New Condition").click() },
  ].forEach(({ mode, fill }) => {
    it(`disables Next while ${mode} a condition is in progress`, () => {
      let release = () => {};
      const held = new Promise<void>((resolve) => {
        release = resolve;
      });
      cy.intercept("POST", `${AppConfig.apiUrl}${documentPath(ORDER)}?*`, (req) =>
        held.then(() => req.reply({ statusCode: 400, body: { message: "Refused" } }))
      ).as("createCondition");
      openPage(documentPath(ORDER));
      addCondition();
      fill();
      cy.contains("button", "Next").should("be.enabled").click();
      // Shorter than the 4s Cypress allows the held response, so a failure here names the button.
      cy.contains("button", "Next", { timeout: 2000 }).should("be.disabled");

      cy.then(() => release());
      cy.wait("@createCondition");
      cy.contains("button", "Next").should("be.enabled");
    });
  });

  describe("adding a condition to an amendment", () => {
    it("keeps the amendment wording and lists documents without headings", () => {
      openPage(documentPath(AMENDMENT));
      cy.wait("@getProjectDocuments").its("request.query").should("deep.include", {
        documentId: AMENDMENT,
        documentType: "3",
      });
      addCondition();
      cy.contains("Amend Existing Condition").should("be.visible");
      cy.contains("Add New Condition").should("be.visible");
      cy.contains("Select from Existing Document").should("be.visible");
      cy.contains("Correct Existing Condition").should("not.exist");
      picker(0).click();
      options().should("contain.text", "Correction Order 1").and("contain.text", "Correction Order 2");
      cy.get(".MuiAutocomplete-groupLabel").should("not.exist");
    });

    it("keeps the generic message on a 400", () => {
      cy.intercept("POST", `${AppConfig.apiUrl}${documentPath(AMENDMENT)}?*`, {
        statusCode: 400,
        body: { message: "Some API message" },
      }).as("createCondition");
      openPage(documentPath(AMENDMENT));
      addCondition();
      chooseCertificateCondition();
      next();
      cy.wait("@createCondition");
      cy.get(".MuiAlert-message").should("have.text", "Failed to create condition");
    });
  });

  describe("Corrects links", () => {
    it("shows -- when the order corrects nothing", () => {
      openPage(documentPath(ORDER));
      cy.get('[data-testid="corrects"]').should("have.text", "Corrects: --");
    });

    it("links to each corrected document", () => {
      documents[ORDER].corrects = [correctsCertificate, correctsOtherOrder];
      openPage(documentPath(ORDER));
      cy.get('[data-testid="corrects"]').should(
        "have.text",
        "Corrects: Environmental Assessment Certificate, Other Order 1"
      );
      cy.get('[data-testid="corrects"] a').should("have.length", 2);
      cy.contains("a", "Environmental Assessment Certificate").should("have.attr", "href", documentPath(CERTIFICATE));
      cy.contains("a", "Other Order 1").should("have.attr", "href", documentPath(OTHER_ORDER));
    });

    [CERTIFICATE, AMENDMENT].forEach((documentId) => {
      it(`shows nothing on ${documentId}`, () => {
        openPage(documentPath(documentId));
        cy.contains("button", "Add Condition").should("exist");
        cy.contains("Corrects:").should("not.exist");
      });
    });

    it("shows a new link after a correction, on returning to the order", () => {
      cy.intercept("POST", `${AppConfig.apiUrl}${documentPath(ORDER)}?*`, (req) => {
        conditions[ORDER] = [condition(501, "5", "Example condition name", "AMEND")];
        documents[ORDER].corrects = [correctsCertificate];
        req.reply({ body: { condition_id: 501 } });
      });
      openPage(documentPath(ORDER));
      cy.get('[data-testid="corrects"]').should("have.text", "Corrects: --");
      addCondition();
      chooseCertificateCondition();
      next();
      cy.contains("5. Example condition name").should("be.visible");

      cy.get('[aria-label="breadcrumb"]').contains("a", "Correction Order 2").click();
      cy.get('[data-testid="corrects"]').should("have.text", "Corrects: Environmental Assessment Certificate");
    });

    it("shows a corrected document's new name after it is renamed", () => {
      documents[ORDER].corrects = [correctsCertificate];
      cy.intercept("PATCH", `${AppConfig.apiUrl}/documents/${CERTIFICATE}`, (req) => {
        const document_label = req.body.document_label;
        documents[CERTIFICATE].document_label = document_label;
        documents[ORDER].corrects = [{ ...correctsCertificate, document_label }];
        req.reply({ body: documents[CERTIFICATE] });
      }).as("renameDocument");
      const router = openPage(documentPath(ORDER));
      cy.contains("a", "Environmental Assessment Certificate").click();
      cy.contains("Corrects:").should("not.exist");
      cy.contains("button", "Edit").click();
      cy.get('input[value="Environmental Assessment Certificate"]').clear().type("Renamed Certificate");
      cy.contains("button", "Save").click();
      cy.wait("@renameDocument");
      cy.contains("h6", "Renamed Certificate").should("be.visible");

      // Open a condition so the document page unmounts, then come back to the order.
      cy.contains("table button", "Example condition name").click();
      cy.contains("5. Example condition name").should("be.visible");
      cy.then(() => router.navigate({ to: documentPath(ORDER) }));
      cy.get('[data-testid="corrects"]').should("have.text", "Corrects: Renamed Certificate");
    });
  });

  it("does not carry an open label edit over to a linked document", () => {
    documents[ORDER].corrects = [correctsCertificate];
    const router = openPage(documentPath(ORDER));
    // Visit the certificate once, so the second visit needs no loading.
    cy.contains("a", "Environmental Assessment Certificate").click();
    cy.contains("h6", "Environmental Assessment Certificate").should("be.visible");
    cy.then(() => router.navigate({ to: documentPath(ORDER) }));
    cy.contains("h6", "Correction Order 2").should("be.visible");
    cy.contains("button", "Edit").click();
    cy.get('[data-testid="corrects"] a').click();
    cy.contains("h6", "Environmental Assessment Certificate").should("be.visible");
    cy.contains("button", "Edit").should("be.visible");
  });

  describe("conditions table", () => {
    it("has no Amended/Corrected In column on an order", () => {
      conditions[ORDER] = [condition(501, "5", "Example condition name", "AMEND")];
      openPage(documentPath(ORDER));
      cy.get("table tbody tr").should("have.length", 1);
      cy.get("table thead").should("contain.text", "Condition Number").and("not.contain.text", "Amended/Corrected In");
      // The first cell is the number, so the row dropped the column too.
      cy.get("table tbody td").first().should("have.text", "5");
    });

    it("labels the column and filter Amended/Corrected In on a certificate", () => {
      openPage(documentPath(CERTIFICATE));
      cy.get("table thead").should("contain.text", "Amended/Corrected In");
      cy.contains('[role="combobox"]', "Amended/Corrected In").should("be.visible");
    });
  });

  describe("condition page while the document type is unknown", () => {
    const correctionPath = `${documentPath(ORDER)}/condition/501`;

    it("waits for the document type before showing a correction", () => {
      conditions[ORDER] = [condition(501, "5", "Example condition name", "AMEND")];
      let releaseDetails = () => {};
      const held = new Promise<void>((resolve) => {
        releaseDetails = resolve;
      });
      cy.intercept("GET", `${AppConfig.apiUrl}/documents/${ORDER}`, (req) =>
        held.then(() => req.reply({ body: documents[ORDER] }))
      );
      openPage(correctionPath);

      // The breadcrumb comes from the condition, so the condition has loaded by now.
      cy.get('[aria-label="breadcrumb"]').should("contain.text", "Example condition name");
      // Shorter than the 4s Cypress allows the held response, so a failure here names the header.
      cy.contains("5. Example condition name", { timeout: 2000 }).should("not.exist");
      cy.get(".MuiSkeleton-root").should("exist");

      cy.then(() => releaseDetails());
      cy.contains("button", "Edit").first().click();
      cy.get('input[value="5"]').clear().type("9");
      cy.contains("button", "Save").first().click();
      cy.contains("this condition is correcting an existing condition.").should("be.visible");
    });

    it("goes to the error page when the document details can't be loaded", () => {
      conditions[ORDER] = [condition(501, "5", "Example condition name", "AMEND")];
      cy.intercept("GET", `${AppConfig.apiUrl}/documents/${ORDER}`, { statusCode: 500, body: {} });
      const router = openPage(correctionPath);

      cy.get(".MuiAlert-message").should("have.text", "Failed to load document details");
      cy.wrap(router).its("state.location.pathname").should("equal", "/error");
    });

    it("stays on the page when only a later refetch of the details fails", () => {
      conditions[ORDER] = [condition(502, "12", "Brand new")];
      cy.intercept("PATCH", `${AppConfig.apiUrl}/conditions/502/edit?*`, { body: condition(502, "13", "Brand new") });
      const path = `${documentPath(ORDER)}/condition/502`;
      const router = openPage(path);
      cy.contains("12. Brand new").should("be.visible");

      // Saving invalidates the details, which are then requested again.
      cy.intercept("GET", `${AppConfig.apiUrl}/documents/${ORDER}`, { statusCode: 500, body: {} }).as("failedRefetch");
      cy.contains("button", "Edit").first().click();
      cy.get('input[value="12"]').clear().type("13");
      cy.contains("button", "Save").first().click();
      cy.wait("@failedRefetch");
      // Give a wrong redirect time to happen.
      cy.wait(500);
      cy.contains("13. Brand new").should("be.visible");
      cy.then(() => expect(router.state.location.pathname).to.equal(path));
    });
  });

  [
    { page: "document", path: documentPath(CERTIFICATE), content: "Example condition name" },
    { page: "create-condition", path: documentPath(CERTIFICATE).replace("/project/", "/create/project/"), content: "Condition Number" },
  ].forEach(({ page, path, content }) => {
    describe(`${page} page when the document details fail`, () => {
      const failDetails = () =>
        cy.intercept("GET", `${AppConfig.apiUrl}/documents/${CERTIFICATE}`, { statusCode: 500, body: {} }).as("failed");

      it("goes to the error page on the first load", () => {
        failDetails();
        const router = openPage(path);
        cy.wrap(router).its("state.location.pathname").should("equal", "/error");
      });

      it("stays on the page when only a later refetch fails", () => {
        const router = openPage(path);
        cy.contains(content).should("be.visible");
        failDetails();
        cy.then(() => {
          queryClient.invalidateQueries({ queryKey: ["document-details"] });
        });
        cy.wait("@failed");
        // Give a wrong redirect time to happen.
        cy.wait(500);
        cy.contains(content).should("be.visible");
        cy.then(() => expect(router.state.location.pathname).to.equal(path));
      });
    });
  });

  describe("changing a condition's number", () => {
    const changeNumber = (from: string, to: string) => {
      cy.contains("button", "Edit").first().click();
      cy.get(`input[value="${from}"]`).clear().type(to);
      cy.contains("button", "Save").first().click();
    };

    it("is refused on a correction, with the correction wording", () => {
      conditions[ORDER] = [condition(501, "5", "Example condition name", "AMEND")];
      openPage(`${documentPath(ORDER)}/condition/501`);
      changeNumber("5", "9");
      cy.contains(
        "The condition number cannot be changed because this condition is correcting an existing condition."
      ).should("be.visible");
    });

    it("is refused on an amendment, with the amendment wording", () => {
      openPage(`${documentPath(AMENDMENT)}/condition/201`);
      changeNumber("7", "9");
      cy.contains(
        "The condition number cannot be changed because this condition is amending an existing condition."
      ).should("be.visible");
    });

    it("is saved on a condition the order added", () => {
      conditions[ORDER] = [condition(502, "12", "Brand new")];
      cy.intercept("PATCH", `${AppConfig.apiUrl}/conditions/502/edit?*`, {
        body: condition(502, "13", "Brand new"),
      }).as("updateCondition");
      openPage(`${documentPath(ORDER)}/condition/502`);
      changeNumber("12", "13");
      cy.wait("@updateCondition").its("request.body").should("deep.equal", { condition_number: "13" });
      cy.contains("13. Brand new").should("be.visible");
    });
  });
});
