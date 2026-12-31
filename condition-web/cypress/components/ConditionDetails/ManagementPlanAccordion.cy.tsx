import { useState } from "react";
import ManagementPlanAccordion from "../../../src/components/ConditionDetails/ConditionAttribute/ManagementPlan/ManagementPlanAccordion";
import { ConditionModel, createDefaultCondition } from "../../../src/models/Condition";
import {
  completeAttributes,
  mountAccordionInRouter,
  recordMessages,
} from "../../utils/accordionTestUtils";
import { setupTokenStorage } from "../../utils/testUtils";

describe("ManagementPlanAccordion", () => {
  let recorder: ReturnType<typeof recordMessages>;

  const mountAccordion = (isApproved: boolean) => {
    const Harness = () => {
      const [condition, setCondition] = useState<ConditionModel>({
        ...createDefaultCondition(),
        condition_id: 999,
        condition_attributes: {
          independent_attributes: [],
          iem_terms: [],
          management_plans: [
            { id: "12", name: "Wetlands Plan", is_approved: isApproved, attributes: completeAttributes },
          ],
        },
      });
      const plan = condition.condition_attributes!.management_plans[0];
      return (
        <ManagementPlanAccordion
          attributes={plan}
          title={plan.name}
          condition={condition}
          setCondition={setCondition}
        />
      );
    };
    mountAccordionInRouter(Harness);
    cy.contains("Wetlands Plan").click();
  };

  const patchReplies = (statusCode: number) =>
    cy.intercept("PATCH", "**/managementplan/12", { statusCode, body: {} }).as("patchPlan");

  const expectOnlyMessage = (message: string) => {
    cy.wrap(recorder).its("messages").should("deep.equal", [message]);
  };

  beforeEach(() => {
    cy.viewport(1280, 800);
    setupTokenStorage();
    cy.intercept("GET", "**/attributekeys/condition/999*", { body: [] });
    recorder = recordMessages();
  });

  afterEach(() => recorder.stop());

  it("says the plan was confirmed", () => {
    patchReplies(200);
    mountAccordion(false);

    cy.contains("button", /^Confirm Management Plan Attributes/).click();

    cy.wait("@patchPlan").its("request.body").should("deep.equal", { is_approved: true });
    cy.contains("button", "Un-confirm Management Plan Attributes").should("be.visible");
    expectOnlyMessage("success: Management plan confirmed");
  });

  it("says the confirmation was removed", () => {
    patchReplies(200);
    mountAccordion(true);

    cy.contains("button", "Un-confirm Management Plan Attributes").click();

    cy.wait("@patchPlan").its("request.body").should("deep.equal", { is_approved: false });
    cy.contains("button", /^Confirm Management Plan Attributes/).should("be.visible");
    expectOnlyMessage("success: Management plan confirmation removed");
  });

  it("says the name was updated", () => {
    patchReplies(200);
    mountAccordion(false);

    cy.contains("button", "Edit").click();
    cy.get('input[placeholder="Enter Management Plan name"]').clear().type("Renamed Plan");
    cy.contains("button", "Save").click();

    cy.wait("@patchPlan").its("request.body").should("deep.equal", { name: "Renamed Plan" });
    cy.contains("Renamed Plan").should("be.visible");
    expectOnlyMessage("success: Management plan name updated successfully");
  });

  it("shows one error when confirming fails", () => {
    patchReplies(500);
    mountAccordion(false);

    cy.contains("button", /^Confirm Management Plan Attributes/).click();

    cy.wait("@patchPlan");
    expectOnlyMessage("error: Failed to confirm management plan");
  });

  it("shows one error when removing the confirmation fails", () => {
    patchReplies(500);
    mountAccordion(true);

    cy.contains("button", "Un-confirm Management Plan Attributes").click();

    cy.wait("@patchPlan");
    expectOnlyMessage("error: Failed to remove management plan confirmation");
  });

  it("shows one error when renaming fails", () => {
    patchReplies(500);
    mountAccordion(false);

    cy.contains("button", "Edit").click();
    cy.get('input[placeholder="Enter Management Plan name"]').clear().type("Renamed Plan");
    cy.contains("button", "Save").click();

    cy.wait("@patchPlan");
    expectOnlyMessage("error: Failed to update management plan name");
  });
});
