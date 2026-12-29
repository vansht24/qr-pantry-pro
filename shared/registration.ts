import { z } from "zod";

// Organization Registration (multi-step) schema
export const organizationRegistrationSchema = z.object({
  organization: z.object({
    name: z
      .string()
      .min(2, "Organization name must be at least 2 characters")
      .max(100, "Organization name must be at most 100 characters"),
  }),
  stores: z
    .array(
      z.object({
        name: z
          .string()
          .min(2, "Store name must be at least 2 characters")
          .max(100, "Store name must be at most 100 characters"),
      }),
    )
    .min(1, "At least one store is required")
    .max(10, "Maximum of 10 stores allowed"),
  // GST + Vendor Details (India-specific)
  vendorDetails: z
    .object({
      gst_number: z
        .string()
        .regex(
          /^\d{2}[A-Z]{5}\d{4}[A-Z]{1}[A-Z\d]{1}[Z]{1}[A-Z\d]{1}$/,
          "Invalid GST number format (15 alphanumeric)",
        )
        .optional()
        .or(z.literal("")),
      owner_name: z
        .string()
        .min(2, "Owner name must be at least 2 characters")
        .optional(),
      owner_phone: z
        .string()
        .regex(/^\+?[0-9\-() ]{7,20}$/, "Invalid phone number")
        .optional(),
      owner_email: z.string().email().optional(),
      msme_number: z.string().optional(),
      business_address: z.string().optional(),
      business_city: z.string().optional(),
      business_state: z.string().optional(),
      business_pin: z
        .string()
        .regex(/^\d{6}$/, "Invalid PIN code (6 digits)")
        .optional(),
    })
    .optional(),
  admin: z.object({
    username: z
      .string()
      .min(3, "Username must be at least 3 characters")
      .max(50, "Username must be at most 50 characters"),
    email: z.string().email("Invalid email address"),
    password: z
      .string()
      .min(6, "Password must be at least 6 characters")
      .max(100, "Password must be at most 100 characters"),
    full_name: z
      .string()
      .min(2, "Full name must be at least 2 characters")
      .max(100, "Full name must be at most 100 characters"),
    phone: z
      .string()
      .optional()
      .refine((val) => !val || /^\+?[0-9\-() ]{7,20}$/.test(val), {
        message: "Invalid phone number format",
      }),
  }),
});

export type OrganizationRegistrationInput = z.infer<
  typeof organizationRegistrationSchema
>;
