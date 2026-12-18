/// <reference types="cypress" />

import { deriveConditionStatus } from "../../../src/utils/conditionStatus";

const confirmed = {
  is_approved: true,
  is_topic_tags_approved: true,
  is_condition_attributes_approved: true,
};

describe("deriveConditionStatus", () => {
  it("is confirmed when every part is confirmed", () => {
    expect(deriveConditionStatus(confirmed)).to.equal("true");
  });

  it("is confirmed for a list row that only carries the combined is_approved", () => {
    expect(deriveConditionStatus({ is_approved: true })).to.equal("true");
  });

  ([
    "is_approved",
    "is_topic_tags_approved",
    "is_condition_attributes_approved",
  ] as const).forEach((flag) => {
    [false, null].forEach((value) => {
      it(`is awaiting confirmation when ${flag} is ${value}`, () => {
        expect(deriveConditionStatus({ ...confirmed, [flag]: value })).to.equal("false");
      });
    });
  });

  it("is data entry required whenever the server says so", () => {
    expect(deriveConditionStatus({ ...confirmed, status: "nodata" })).to.equal("nodata");
  });
});
