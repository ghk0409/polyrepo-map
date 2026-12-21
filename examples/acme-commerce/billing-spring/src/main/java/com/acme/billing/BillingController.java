package com.acme.billing;

import jakarta.persistence.Entity;
import jakarta.persistence.Table;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.web.bind.annotation.*;

@Entity
@Table(name = "commerce_orders")
@RestController
@RequestMapping("/api/v1/billing")
public class BillingController {
    private KafkaTemplate<String, String> kafkaTemplate;

    @GetMapping("/invoices")
    public String listInvoices() {
        return "[]";
    }

    @PostMapping("/charge")
    public String charge() {
        kafkaTemplate.send("billing.settled", "ok");
        return "charged";
    }

    @KafkaListener(topics = "order.created")
    public void onOrderCreated(String payload) {
    }
}
