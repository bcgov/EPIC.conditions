import { useState } from "react";
import IEMTermsAccordion from "../../../src/components/ConditionDetails/ConditionAttribute/IEMTerms/IEMTermsAccordion";
import { ConditionModel, createDefaultCondition } from "../../../src/models/Condition";
import {
  completeAttributes,
  mountAccordionInRouter,
  recordMessages,
} from "../../utils/accordionTestUtils";
import { setupTokenStorage } from "../../utils/testUtils";

describe("IEMTermsAccordion", () => {
  let recorder: ReturnType<typeof recordMessages>;

  const mountAccordion = (isApproved = false) => {
    const onDelete = cy.stub().as("onDelete");
    const Harness = () => {
      const [condition, setCondition] = useState<ConditionModel>({
        ...createDefaultCondition(),
        condition_id: 999,
        condition_attributes: {
          independent_attributes: [],
          management_plans: [],
          iem_terms: [
            { id: "12", name: "IEM Terms 1", is_approved: isApproved, attributes: completeAttributes },
          ],
        },
      });
      const terms = condition.condition_attributes!.iem_terms[0];
      return (
        <IEMTermsAccordion
          attributes={terms}
          title={terms.name}
          condition={condition}
          setCondition={setCondition}
          onDelete={onDelete}
        />
      );
    };
    mountAccordionInRouter(Harness);
  };

  const patchReplies = (statusCode: number) =>
    cy.intercept("PATCH", "**/iemterms/12", { statusCode, body: {} }).as("patchTerms");

  const expand = () => cy.contains("IEM Terms 1").click();

  const rename = () => {
    cy.contains("button", "Edit").click();
    cy.get(".MuiAccordionSummary-root input").clear().type("Renamed Terms");
    cy.contains("button", "Save").click();
  };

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

  it("says the terms were confirmed", () => {
    patchReplies(200);
    mountAccordion();
    expand();

    cy.contains("button", /^Confirm IEM ToE Attributes/).click();

    cy.wait("@patchTerms").its("request.body").should("deep.equal", { is_approved: true });
    cy.contains("button", "Un-confirm IEM ToE Attributes").should("be.visible");
    expectOnlyMessage("success: IEM Terms of Engagement confirmed");
  });

  it("says the confirmation was removed", () => {
    patchReplies(200);
    mountAccordion(true);
    expand();

    cy.contains("button", "Un-confirm IEM ToE Attributes").click();

    cy.wait("@patchTerms").its("request.body").should("deep.equal", { is_approved: false });
    cy.contains("button", /^Confirm IEM ToE Attributes/).should("be.visible");
    expectOnlyMessage("success: IEM Terms of Engagement confirmation removed");
  });

  it("says the name was updated", () => {
    patchReplies(200);
    mountAccordion();
    expand();

    rename();

    cy.wait("@patchTerms").its("request.body").should("deep.equal", { name: "Renamed Terms" });
    cy.contains("Renamed Terms").should("be.visible");
    expectOnlyMessage("success: IEM Terms of Engagement name updated successfully");
  });

  it("shows one error when confirming fails", () => {
    patchReplies(500);
    mountAccordion();
    expand();

    cy.contains("button", /^Confirm IEM ToE Attributes/).click();

    cy.wait("@patchTerms");
    expectOnlyMessage("error: Failed to confirm IEM Terms of Engagement");
  });

  it("shows one error when removing the confirmation fails", () => {
    patchReplies(500);
    mountAccordion(true);
    expand();

    cy.contains("button", "Un-confirm IEM ToE Attributes").click();

    cy.wait("@patchTerms");
    expectOnlyMessage("error: Failed to remove IEM Terms of Engagement confirmation");
  });

  it("shows one error when renaming fails", () => {
    patchReplies(500);
    mountAccordion();
    expand();

    rename();

    cy.wait("@patchTerms");
    expectOnlyMessage("error: Failed to update IEM Terms of Engagement name");
  });
});
