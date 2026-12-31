import { ArrowForwardIos } from "@mui/icons-material";
import { Link, TableCell, TableRow, Typography } from "@mui/material";
import { BCDesignTokens } from "epic.theme";
import DocumentStatusChip from "../Projects/DocumentStatusChip";
import { AllDocumentModel, DocumentStatus } from "@/models/Document";
import { useNavigate } from "@tanstack/react-router";
import { CorrectsLinks } from "./CorrectsLinks";

interface DocumentRowProps {
  projectId: string;
  document: AllDocumentModel;
  amendments?: AllDocumentModel[];
  isAmendment?: boolean;
  showCorrects?: boolean;
}

const border = `1px solid ${BCDesignTokens.surfaceColorBorderDefault}`;

function DocumentRow({ projectId, document, isAmendment, showCorrects }: Omit<DocumentRowProps, "amendments">) {
  const navigate = useNavigate();
  const handleOnDocumentClick = () => {
    if (projectId) {
      navigate({
        to: `/conditions/project/${projectId}/document/${document.document_id}`,
      });
    }
  };

  return (
    <TableRow
      key={`row-${document.document_id}`}
      sx={{
        "&:hover": {
          backgroundColor: BCDesignTokens.surfaceColorMenusHover,
        },
      }}
    >
      <TableCell
        align="left"
        sx={{
          borderBottom: border,
          pt: BCDesignTokens.layoutPaddingXsmall,
          pb: BCDesignTokens.layoutPaddingSmall,
          px: BCDesignTokens.layoutPaddingXsmall,
          paddingLeft: isAmendment ? 6 : BCDesignTokens.layoutPaddingXsmall,
        }}
      >
        <Link
          sx={{
            color: BCDesignTokens.themeBlue90,
            textDecoration: "none",
            display: "flex",
            alignItems: "center",
          }}
          component={"button"}
          onClick={() => handleOnDocumentClick()}
        >
          <Typography
            color={BCDesignTokens.themeBlue90}
            fontWeight={"bold"}
            fontSize={18}
            align="left"
          >
            {document.document_label ?? "--"}
          </Typography>
          <ArrowForwardIos fontSize="small" />
        </Link>
      </TableCell>
      {showCorrects && (
        <TableCell
          align="left"
          sx={{
            borderBottom: border,
            pt: BCDesignTokens.layoutPaddingXsmall,
            pb: BCDesignTokens.layoutPaddingSmall,
            px: BCDesignTokens.layoutPaddingXsmall,
          }}
        >
          <CorrectsLinks projectId={projectId} corrects={document.corrects} onePerLine />
        </TableCell>
      )}
      <TableCell
        align="right"
        sx={{
          borderBottom: border,
          pt: BCDesignTokens.layoutPaddingXsmall,
          pb: BCDesignTokens.layoutPaddingSmall,
          px: BCDesignTokens.layoutPaddingXsmall,
        }}
      >
        {document.year_issued ?? "--"}
      </TableCell>
      <TableCell
        align="right"
        sx={{
          borderBottom: border,
          pt: BCDesignTokens.layoutPaddingXsmall,
          pb: BCDesignTokens.layoutPaddingSmall,
          px: BCDesignTokens.layoutPaddingXsmall,
        }}
      >
        <DocumentStatusChip status={document.status === null ? "nodata" : String(document.status) as DocumentStatus} />
      </TableCell>
    </TableRow>
  );
}

export default function DocumentTableRow({ projectId, document, amendments, showCorrects }: DocumentRowProps) {
  return (
    <>
      <DocumentRow projectId={projectId} document={document} showCorrects={showCorrects} />
      {amendments?.map((amendment) => (
        <DocumentRow
          key={amendment.document_id}
          projectId={projectId}
          document={amendment}
          isAmendment
          showCorrects={showCorrects}
        />
      ))}
    </>
  );
}
