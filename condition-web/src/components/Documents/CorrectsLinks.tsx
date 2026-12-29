import { Fragment } from "react";
import { Link } from "@tanstack/react-router";
import { BCDesignTokens } from "epic.theme";
import { CorrectedDocumentModel } from "@/models/Document";

type CorrectsLinksProps = {
  projectId: string;
  corrects?: CorrectedDocumentModel[];
  onePerLine?: boolean;
};

/** Links to the documents a Correction Order corrects, or "--" when there are none. */
export const CorrectsLinks = ({ projectId, corrects, onePerLine = false }: CorrectsLinksProps) => {
  if (!corrects?.length) return <>--</>;

  return (
    <>
      {corrects.map(({ document_id, document_label }, index) => (
        <Fragment key={document_id}>
          {index > 0 && (onePerLine ? <br /> : ", ")}
          <Link
            to={`/conditions/project/${projectId}/document/${document_id}`}
            style={{ color: BCDesignTokens.typographyColorLink, textDecoration: "underline" }}
          >
            {document_label}
          </Link>
        </Fragment>
      ))}
    </>
  );
};
