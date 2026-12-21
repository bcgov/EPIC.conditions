import { mount } from "cypress/react18";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthContext } from "react-oidc-context";
import { createRouter, RouterProvider } from "@tanstack/react-router";
import { AppConfig } from "../../../../src/utils/config";
import { routeTree } from "../../../../src/routeTree.gen";
import { mockAuth, setupTokenStorage } from "../../../utils/testUtils";
import {
  mockAuthentication,
  mockStaffUser,
  mockProjects,
  mockDocumentTypes,
  mockConditions
} from "../../../utils/mockConstants";
import { ThemeProvider } from '@mui/material/styles';
import { theme } from "../../../../src/styles/theme";

describe("projects page", () => {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
    },
  });

  const mountDefaultPage = () => {
    const router = createRouter({
      routeTree,
      context: { authentication: mockAuth },
    });

    router.navigate({ to: `/projects` });

    mount(
      <ThemeProvider theme={theme}>
        <QueryClientProvider client={queryClient}>
          <AuthContext.Provider value={mockAuthentication}>
            <RouterProvider
              router={router}
              context={{
                authentication: mockAuthentication,
              }}
            />
          </AuthContext.Provider>
        </QueryClientProvider>
      </ThemeProvider>
      );
  };

  beforeEach(() => {
    cy.viewport(1280, 800);
    setupTokenStorage();

    cy.intercept(
      "GET",
      `${AppConfig.apiUrl}/users/guid/${mockStaffUser.auth_guid}`,
      { body: mockStaffUser }
    ).as("getStaffUser");

    queryClient.clear();
  });

  it("renders projects from API", () => {
    cy.intercept("GET", `${AppConfig.apiUrl}/projects`, {
      body: mockProjects,
    }).as("getProjects");

    cy.intercept("GET", `${AppConfig.apiUrl}/documents/type`, {
      body: mockDocumentTypes,
    }).as("getDocumentTypes");
    mountDefaultPage();

    cy.contains(mockProjects[0].project_name).should("exist");
    cy.contains(mockProjects[0].documents[0].document_category).should("exist");
  });

  it("opens Add Document modal and selects a project", () => {
    cy.intercept("GET", `${AppConfig.apiUrl}/projects`, {
      body: mockProjects,
    }).as("getProjects");

    cy.intercept("GET", `${AppConfig.apiUrl}/documents/type`, {
      body: mockDocumentTypes,
    }).as("getDocumentTypes");

    mountDefaultPage();

    // Click the "+ Add Document" button
    cy.contains("Add Document").click();

    // Assert modal is visible with label
    cy.contains("Add Document").should("exist");

    // Open project selector dropdown
    cy.get('[data-testid="project-selector-input"]').click();

    // Select option from dropdown
    cy.get('li[role="option"]').contains('Project Name').click();
  });

  it("navigates to consolidated conditions when clicking View Consolidated Conditions", () => {
    cy.intercept("GET", `${AppConfig.apiUrl}/projects`, {
      body: mockProjects,
    }).as("getProjects");

    cy.intercept("GET", `${AppConfig.apiUrl}/documents/type`, {
      body: mockDocumentTypes,
    }).as("getDocumentTypes");

    // ✅ Intercept consolidated conditions API
    cy.intercept(
      "GET",
      `${AppConfig.apiUrl}/conditions/project/c668a5210cdd8a970fb42722?all_conditions=true&category_id=`,
      { body: mockConditions }
    ).as("getConsolidatedConditions");

    mountDefaultPage();

    // Click the "View Consolidated Conditions" button
    cy.contains("View Consolidated Conditions").click();

    // Wait for API call
    cy.wait("@getConsolidatedConditions");

    // Assert navigation
    cy.url().should(
      "include",
      "/projects/c668a5210cdd8a970fb42722/consolidated-conditions"
    );

    // Assert that mock conditions data rendered
    cy.contains("Test Condition").should("exist"); // adjust key text from mockConditions
  });

  it("returns to page 1 when searching from a later page", () => {
    const manyProjects = [
      ...Array.from({ length: 11 }, (_, i) => ({
        ...mockProjects[0],
        project_id: `project-${i + 1}`,
        project_name: `Mine ${i + 1}`,
      })),
      { ...mockProjects[0], project_id: "red-chris", project_name: "Red Chris" },
    ];

    cy.intercept("GET", `${AppConfig.apiUrl}/projects`, {
      body: manyProjects,
    }).as("getProjects");

    cy.intercept("GET", `${AppConfig.apiUrl}/documents/type`, {
      body: mockDocumentTypes,
    }).as("getDocumentTypes");

    mountDefaultPage();

    cy.get('button[aria-label="Go to page 2"]').click();
    cy.contains("Showing 11 to 12 of 12 results").should("exist");

    // "mine" matches 11 projects, so page 2 stays valid but is still the wrong page
    cy.get('input[placeholder="Search Projects"]').type("mine");
    cy.contains("Showing 1 to 10 of 11 results").should("exist");

    cy.get('button[aria-label="Go to page 2"]').click();
    cy.contains("Showing 11 to 11 of 11 results").should("exist");

    cy.get('input[placeholder="Search Projects"]').clear().type("red chris");
    cy.contains("Showing 1 to 1 of 1 results").should("exist");
    cy.contains("Red Chris").should("exist");
  });
});
